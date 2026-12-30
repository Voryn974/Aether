import {
  box,
  stack,
  make,
  heading,
  chip,
  hint,
  para,
  btn,
  notice,
  commitButton,
  confirmAction,
  select,
  options,
  problem,
  toast,
} from "./kit.js";

// A disabled button loses keyboard focus. Keep the same control mounted while
// the native permission change settles and ignore repeat activations.
export function permissionButton(label, run, cls = "secondary", glyph = null) {
  const button = btn(
    label,
    glyph,
    async () => {
      if (!button.isConnected || button.disabled || button.hasAttribute("aria-busy")) return;
      button.setAttribute("aria-busy", "true");
      button.setAttribute("aria-disabled", "true");
      try {
        await run();
      } catch (error) {
        if (button.isConnected) problem(error);
      } finally {
        button.removeAttribute("aria-busy");
        button.removeAttribute("aria-disabled");
      }
    },
    cls,
  );
  return button;
}

export function cloudFeatures(ctx) {
  const title = make("summary");
  const list = box("permission-list");
  const card = make(
    "details",
    "card permission-card",
    title,
    stack(
      hint(
        "Cloud APIs must be on first. Each feature asks before sharing. Blocking a feature also stops its pending cloud calls. These choices last until you close this workspace.",
      ),
      hint(
        "Inbox refreshes and market data have separate switches. Blocking AI drafts here leaves those connections unchanged.",
      ),
      list,
    ),
  );
  card.id = "cloud-features";
  function update() {
    const blocked = ctx.state.features.filter((item) => item.blocked).length;
    title.textContent = "Cloud access by feature · " + blocked + " blocked";
    for (const { id, label, blocked } of ctx.state.features) {
      const { action, status } = rows.get(id);
      status.textContent = blocked ? "Blocked" : "Ask first";
      status.classList.toggle("good", blocked);
      action.disabled = ctx.state.locked;
      action.textContent = blocked ? "Ask first" : "Block";
      action.setAttribute(
        "aria-label",
        (blocked ? "Ask before sharing from " : "Block cloud access for ") + label,
      );
    }
  }
  const rows = new Map();
  for (const { id, label } of ctx.state.features) {
    const status = chip("");
    const action = permissionButton("", async () => {
      const allow = ctx.state.features.find((item) => item.id === id).blocked;
      if (
        allow &&
        !(await confirmAction(
          "Allow reviews for " + label + "?",
          box(
            "permission-review",
            para("You’ll still need to approve each send. Market desk can also ask for one round."),
          ),
          "Ask first",
        ))
      )
        return;
      if (!action.isConnected || ctx.state.locked) return;
      try {
        await ctx.api("cloud-feature", { feature: id, allow, confirm: true });
      } finally {
        await ctx.refresh();
        if (list.isConnected) update();
      }
      if (list.isConnected && !document.getElementById("dialog").open)
        toast(label + (allow ? " will ask before sharing." : " cloud access blocked."));
    });
    action.id = "feature-" + id;
    rows.set(id, { action, status });
    list.append(box("permission-item", box("grow", label), status, action));
  }
  update();
  return card;
}

export function deviceKeys(ctx, provider, refresh, useStore) {
  const { id, name } = provider;
  const store = ctx.state.credentialStore;
  if (!store) return null;
  const labels = {
    save: [
      "Save a copy",
      "Save this key in " + store + "?",
      "Replace any saved " +
        name +
        " key for this profile. It stays in your OS account after Aether closes or you clear this session.",
      "Key saved in " + store,
    ],
    load: [
      "Load saved key",
      "Load from " + store + "?",
      "Use the saved " +
        name +
        " key for this profile until the session ends or expires. This replaces any connected session key. Nothing will be sent to the provider.",
      "Saved key connected for this session",
    ],
    delete: [
      "Delete saved key",
      "Delete from " + store + "?",
      "Delete the saved " +
        name +
        " key for this profile and forget any connected session key. This cannot revoke the key with your provider.",
      "No " + name + " key is saved for this profile",
    ],
  };
  const actions = box("row wrap");
  for (const [operation, [title, question, detail, success]] of Object.entries(labels)) {
    const remove = operation === "delete";
    const button = permissionButton(
      title,
      async () => {
        const approved = await confirmAction(
          question,
          box(
            "stack os-key-review",
            heading(name),
            para(detail),
            hint(
              "The OS may ask you to unlock its credential store. Other software under your OS account may have access.",
            ),
          ),
          title,
          remove ? "danger" : "primary",
        );
        if (!approved || !actions.isConnected) return;
        try {
          // Disconnect at once, even if the store is still waiting on a prompt.
          if (remove && ctx.state.keys.includes(id)) {
            await ctx.api("key", { provider: id, key: "" });
            await refresh();
          }
          await useStore(() =>
            ctx.api("credential", { provider: id, operation, confirm: operation + ":" + id }),
          );
        } finally {
          await refresh();
        }
        if (actions.isConnected && !document.getElementById("dialog").open) toast(success);
      },
      remove ? "subtle" : "secondary",
    );
    button.id = "device-" + operation + "-" + id;
    button.disabled =
      (!remove && !ctx.state.cloud) || (operation === "save" && !ctx.state.keys.includes(id));
    actions.append(button);
  }
  const panel = make(
    "details",
    "cloud-models os-keys",
    make("summary", "", name + " · " + store),
    stack(
      hint(
        "Manage the saved key for this profile. Aether never displays it. Deleting it here does not revoke it with the provider.",
      ),
      actions,
    ),
  );
  panel.id = "device-keys-" + id;
  return panel;
}

export function requestMonitor(ctx) {
  const list = box("request-list");
  const note = hint("");
  note.setAttribute("role", "status");
  const filter = select([["", "All features"]]);
  filter.setAttribute("aria-label", "Filter requests by feature");
  let entries = [],
    timer,
    checking = false,
    revision = 0;
  function draw() {
    const rows = entries.filter((item) => !filter.value || item.feature === filter.value);
    note.textContent = rows.length + (rows.length === 1 ? " request" : " requests") + " · Latest first";
    list.replaceChildren(
      ...rows.map((item) =>
        box(
          "request-line",
          hint(item.time),
          box("grow", make("strong", "", item.host), hint(item.feature)),
          chip(item.route),
        ),
      ),
    );
    if (!rows.length)
      list.append(notice("No external requests recorded for this selection.", "shield"));
  }
  async function load() {
    clearTimeout(timer);
    if (!panel.open || !panel.isConnected || checking) return;
    const current = revision;
    checking = true;
    try {
      const { requests } = await ctx.api("request-monitor");
      if (!panel.open || !panel.isConnected || revision !== current) return;
      if (note.textContent && JSON.stringify(entries) === JSON.stringify(requests)) return;
      entries = requests;
      const choices = [...new Set(entries.map((item) => item.feature))].sort();
      options(filter, [["", "All features"], ...choices], filter.value);
      draw();
    } catch (err) {
      if (panel.isConnected) problem(err);
    } finally {
      checking = false;
      if (panel.open && panel.isConnected) timer = setTimeout(load, 4000);
    }
  }
  const clear = commitButton(
    "Clear monitor",
    "trash",
    async () => {
      if (
        !(await confirmAction(
          "Clear recorded destinations?",
          para(
            "This removes the session’s destination list. It does not stop requests or delete data from a provider.",
          ),
          "Clear monitor",
          "danger",
        ))
      )
        return;
      await ctx.api("request-monitor-clear", { confirm: true });
      revision++;
      entries = [];
      options(filter, [["", "All features"]]);
      draw();
      await load();
    },
    "subtle",
  );
  const panel = make(
    "details",
    "card permission-card",
    make("summary", "", "Request monitor"),
    stack(
      para(
        "Aether’s last 100 external request attempts, including retries and polling. An attempt can fail before data is sent.",
      ),
      hint(
        "Session only. No prompts, account identifiers, URL paths or key values. Local services and other apps are outside this monitor.",
      ),
      box("row wrap monitor-toolbar", filter, btn("Refresh", "refresh", load, "secondary"), clear),
      note,
      list,
    ),
  );
  panel.id = "request-monitor";
  panel.ontoggle = load;
  filter.onchange = draw;
  return panel;
}
