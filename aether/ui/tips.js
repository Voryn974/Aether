import { $, box, btn, chip, heading, hint, make, row, spacer, stack, tool } from "./kit.js";
import { icon } from "./icons.js";
import { topics } from "./tip-topics.js";
import { filePath, setStatus } from "./file-sets.js";
import { folders, tipPlan } from "./tip-plan.js";

const switches = {
  market: [
    ["#mk-explore", "paper"],
    ["#mk-practice", "practice"],
  ],
  agents: [
    ["#ag-canvas", "canvas"],
    ["#ag-activity", "agentActivity"],
  ],
  vault: [["#vault-views button:nth-child(2)", "graph"]],
  usage: [['[aria-label="Usage views"] button:nth-child(2)', "machine"]],
  insights: [
    ['[aria-label="Insights views"] button:nth-child(2)', "recovery"],
    ['[aria-label="Insights views"] button:nth-child(3)', "sources"],
  ],
  meals: [
    [".meal-layout > .tabs button:nth-child(2)", "recipes"],
    [".meal-layout > .tabs button:nth-child(3)", "groceries"],
    [".meal-layout > .tabs button:nth-child(4)", "pantry"],
  ],
};

function activeTab(page) {
  const current = $(page);
  return switches[page]?.find(
    ([selector]) => current?.querySelector(selector)?.getAttribute("aria-pressed") === "true",
  )?.[1];
}

function steps([, ...items]) {
  return make("ol", "tips-steps", ...items.map((step) => make("li", "", step)));
}

function fold(label, content) {
  return make("details", "tips-more", make("summary", "", label), content);
}

function folderList(hw, copy) {
  const root = hw.root;
  const items = stack(
    hint("Your model library"),
    row(
      make("code", "grow", root),
      tool("Copy library path", "copy", () => copy(root)),
    ),
    hint(
      "Downloads are placed automatically. Keep the .index folder and generated filenames unchanged.",
    ),
  );
  for (const [folder, detail] of folders) {
    items.append(
      row(
        make("code", "", folder + "/"),
        spacer(),
        tool("Copy " + folder + " folder path", "copy", () => copy(filePath(hw, folder))),
      ),
      hint(detail),
    );
  }
  items.append(
    row(
      make("code", "", "aether_paths.yaml"),
      spacer(),
      tool("Copy path to aether_paths.yaml", "copy", () => copy(hw.comfy_config)),
    ),
    hint("Share this generated folder map with a trusted local ComfyUI server."),
  );
  return fold("Model folders on this device", items);
}

function fileList(set, inventory, selected) {
  const status = setStatus(set, inventory, selected);
  const content = stack(
    hint(set.note),
    hint(
      "Each row shows the destination folder. Publisher filenames change to local names after installation.",
    ),
  );
  for (const part of status.rows) {
    const file = part.installed?.local_name || part.file.split("/").pop();
    const badge = part.installed
      ? chip("Installed", "good")
      : chip(part.optional ? (part.selected ? "Selected" : "Optional") : "Needed");
    content.append(row(box("grow", part.role), badge), make("code", "", part.category + "/" + file));
  }
  return fold(set.name + " · " + status.ready + "/" + status.required + " required", content);
}

// One non-modal panel follows page changes. A dialog can host the same panel
// temporarily so keyboard users can read instructions without losing a draft.
export function initTips(ctx) {
  const panel = $("tips-panel"),
    toggle = $("tips-toggle"),
    host = $("tips-host");
  const body = $("tips-body"),
    caption = $("tips-context");
  let last = "",
    daily = {},
    inline = null;
  const observer = new MutationObserver(update);
  function watch(page) {
    observer.disconnect();
    if (!switches[page] && page !== "studio") return;
    const visible = $(page);
    if (visible)
      observer.observe(visible, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ["aria-pressed", "open"],
      });
  }
  function update() {
    if (panel.hidden) return;
    const current = ctx.context();
    const { page, title, library, starter, extras } = current;
    const plan = inline?.plan || tipPlan({ ...current, tab: current.tab || activeTab(page) });
    const keys = plan.filter((key) => Object.hasOwn(topics, key) || Object.hasOwn(daily, key));
    if (!keys.length) return;
    const hw = library?.hardware;
    const version = [
      page,
      inline?.title,
      current.tab,
      ...keys,
      current.port,
      current.lock,
      starter?.id,
      ...(extras || []),
      hw?.root,
      ...(starter && library ? library.inventory.map((item) => item.id) : []),
    ].join("|");
    if (last === version) return;
    last = version;
    watch(page);
    const content = (key) => topics[key] || daily[key];
    const first = keys.shift();
    const topic = content(first);
    caption.textContent = inline?.title || title;
    body.replaceChildren(heading(topic[0]), steps(topic));
    if (current.port && !inline) body.append(hint("Selected service · 127.0.0.1:" + current.port));
    const actions = inline && first !== "chat" ? [] : ctx.actions(first);
    if (actions.length)
      body.append(
        box(
          "row wrap tips-actions",
          ...actions.map(([label, glyph, run]) =>
            btn(label, glyph, () => {
              if (inline) leaveDialog();
              run();
            }),
          ),
        ),
      );
    if (!inline && current.lock && ["library", "chat", "studio", "privacy"].includes(page))
      body.append(hint("External access is locked until you restart Aether."));
    if (hw && (inline ? first === "chat" : ["library", "studio", "chat"].includes(page))) {
      if (starter) body.append(fileList(starter, library.inventory, extras));
      body.append(folderList(hw, ctx.copy));
    }
    for (const key of keys) {
      const entry = content(key);
      body.append(fold(entry[0], steps(entry)));
    }
    body.scrollTop = 0;
  }
  function show(value, focus = true) {
    panel.hidden = !value;
    toggle.setAttribute("aria-expanded", String(value && !inline));
    inline?.button.setAttribute("aria-expanded", String(value));
    if (value) {
      last = "";
      update();
      if (focus) panel.focus({ preventScroll: true });
    } else {
      observer.disconnect();
      if (focus) (inline?.button || toggle).focus({ preventScroll: true });
    }
  }
  function leaveDialog() {
    if (!inline) return;
    const { previous } = inline;
    inline = null;
    host.append(panel);
    show(previous, false);
  }
  function dialogButton(title, plan, dialog = $("dialog")) {
    const container = dialog.querySelector("#dialogbody, .look-body");
    const action = btn(
      "Tips",
      "help",
      () => {
        if (inline) return leaveDialog();
        inline = { title, plan, dialog, button: action, previous: !panel.hidden };
        container.prepend(panel);
        container.scrollTop = 0;
        show(true);
      },
      "subtle",
    );
    action.setAttribute("aria-controls", panel.id);
    action.setAttribute("aria-expanded", "false");
    return action;
  }
  function close() {
    if (inline) {
      const button = inline.button;
      leaveDialog();
      button.focus();
    } else show(false);
  }
  $("tips-close").onclick = close;
  toggle.onclick = () => show(panel.hidden);
  $("tips-heading").prepend(icon("help", 19));
  const dialogs = new MutationObserver(() => {
    if (inline && (!inline.dialog.open || !inline.button.isConnected || !panel.isConnected))
      leaveDialog();
  });
  for (const dialog of [$("dialog"), $("appearance")])
    dialogs.observe(dialog, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: ["open"],
    });
  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || event.isComposing || event.repeat) return;
    const dialog = document.querySelector("dialog[open]");
    if (dialog && !inline) {
      const trigger = dialog.querySelector('[aria-controls="tips-panel"]');
      if (event.key === "F1" && trigger) {
        event.preventDefault();
        trigger.click();
      }
      return;
    }
    if (event.key === "Escape" && !panel.hidden) {
      event.preventDefault();
      close();
    } else if (event.key === "F1") {
      event.preventDefault();
      if (inline) close();
      else show(panel.hidden);
    }
  });
  return {
    update,
    dialogButton,
    show,
    setDaily(value) {
      daily = value;
      update();
    },
  };
}
