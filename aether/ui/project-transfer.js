// Short-lived, local project review. Only action names and a host-issued ticket go back.
import {
  $,
  box,
  btn,
  chip,
  closeModal,
  field,
  heading,
  hint,
  input,
  make,
  modal,
  notice,
  requireValid,
  select,
  stack,
  toast,
} from "./kit.js";
import { icon } from "./icons.js";
import { transcripts } from "./transcripts.js";

const words = {
  brief: "Brief",
  note: "Note",
  file: "Snapshot",
  memory: "Memory",
  chat: "Saved chat",
};
const count = (n, word) => n + " " + word + (n === 1 ? "" : "s");
const date = (seconds) => new Date(seconds * 1000).toLocaleString();

function password(name) {
  const control = input("12–256 characters", "", "password");
  // A DOM length cap could silently truncate a pasted password or count a
  // supplementary character twice. Match the profile library's character count.
  Object.assign(control, { id: "pt-" + name, required: true });
  return control;
}

function checkPassword(value) {
  if (value.length > 512 || [...value.trim()].length < 12 || [...value].length > 256)
    throw Error("Use a transfer password of 12–256 characters.");
}

function storage(data) {
  if (!data.protected)
    return notice(
      "Standard is session only. Imported projects disappear on clear or close. Saved chats require a protected profile with chat saving on.",
      "clock",
    );
  return hint(
    data.history
      ? "Saved chats keep their original dates. " +
          (data.days
            ? "This profile keeps chats for " + count(data.days, "day") + "."
            : "This profile keeps chats until deletion.")
      : "Chats are unavailable while saving is off. Enable Save new Assistant conversations in Profiles before starting a transfer.",
  );
}

function itemLabel(item) {
  if (item.kind === "chat") return item.turns[0].question.slice(0, 65);
  if (item.kind === "memory") return item.text.slice(0, 80);
  return item.title || "Project brief";
}

function preview(ctx, item) {
  const content = box("pt-content");
  if (item.kind !== "chat") {
    content.append(make("p", "", item.text));
    return content;
  }
  for (const turn of item.turns) {
    const entry = box(
      "pt-turn",
      hint(date(turn.time)),
      make("strong", "", "You"),
      make("p", "", turn.question),
    );
    for (const answer of turn.answers) {
      const provider = ctx.provider(answer.provider);
      entry.append(
        make("strong", "", (provider?.name || answer.provider) + " · " + answer.model),
        make("p", "", answer.text),
      );
    }
    content.append(entry);
  }
  return content;
}

function actionText(plan, kind) {
  if (plan.op === "approve") return "Approve memory";
  if (plan.op === "include") return "Include";
  if (plan.op === "copy") {
    if (kind === "chat") return "Keep separate chat";
    return (kind === "brief" ? "Save as note " : "Keep copy ") + "“" + plan.title + "”";
  }
  if (plan.op === "skip") return plan.reason;
  return "Add";
}

function itemCard(ctx, item, plan, control, local) {
  const kind = item.kind;
  const detail = make("details", "pt-detail");
  const title = make("strong", "", itemLabel(item));
  const summary = make("summary", "", title);
  if (kind === "chat") {
    const models = new Set(
      item.turns.flatMap((turn) => turn.answers.map((answer) => answer.model)),
    );
    summary.append(
      hint(
        count(item.turns.length, "turn") +
          " · " +
          [...models].slice(0, 3).join(", ") +
          (models.size > 3 ? "…" : ""),
      ),
    );
  }
  detail.append(summary);
  detail.ontoggle = () => {
    if (detail.open && detail.childElementCount === 1) {
      if (local)
        detail.append(hint("In this project"), preview(ctx, local), hint("In the transfer"));
      detail.append(preview(ctx, item));
    }
  };
  const badges = box("pt-kinds", make("span", "", words[kind]));
  if (plan.status === "duplicate") badges.append(chip("Duplicate"));
  if (plan.status === "conflict") badges.append(chip("Conflict"));
  const line = box("pt-line", badges);
  if (!control || plan.op === "skip") {
    line.append(hint(actionText(plan, kind)));
  } else if (plan.op === "copy") {
    line.append(control);
  } else {
    line.append(make("label", "pt-pick", control, actionText(plan, kind)));
  }
  const card = box("pt-item", line, detail);
  card.dataset.kind = kind;
  card.dataset.status = plan.status || "new";
  if (plan.op === "copy" && control) card.append(hint(actionText(plan, kind)));
  return card;
}

function selectionSummary(items) {
  const chats = items.filter((item) => item.kind === "chat");
  const memories = items.filter((item) => item.kind === "memory").length;
  const references = items.length - chats.length - memories;
  return [
    references ? count(references, "reference") : "",
    memories ? memories + (memories === 1 ? " memory" : " memories") : "",
    chats.length
      ? count(chats.length, "chat") +
        " · " +
        count(
          chats.reduce((n, item) => n + item.turns.length, 0),
          "turn",
        )
      : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

function localMatch(state, target, item) {
  const entry = state.projects.find((project) => project.id === target);
  if (item.kind === "brief" && entry?.brief) return { kind: "brief", text: entry.brief };
  if (!item.title) return null;
  return entry?.sources.find((row) => row.title.toLowerCase() === item.title.toLowerCase());
}

export function projectTransfer(ctx, data, project, active, updated) {
  const outgoing = !!project;
  const dialog = $("dialog");
  const content = box("stack pt-body");
  const message = box("pt-error bad");
  message.setAttribute("role", "alert");
  const panel = stack(message, content);
  let review,
    token,
    timer,
    disposed = false;
  let destination = "new",
    projectTitle = "";
  let plans = [],
    controls = [],
    operations = [];
  const current = () =>
    !disposed && active() && dialog.open && panel.parentElement === $("dialogbody");
  const cancel = (value) => {
    if (value) ctx.api("project-transfer-cancel", { token: value }).catch(() => {});
  };
  function wipe() {
    for (const secret of panel.querySelectorAll('input[type="password"]')) secret.value = "";
  }
  function dispose() {
    if (disposed) return;
    disposed = true;
    observer.disconnect();
    clearTimeout(timer);
    wipe();
    cancel(token);
    panel.replaceChildren();
  }
  const observer = new MutationObserver(() => {
    if (!current()) dispose();
  });
  function show(title, body, buttons) {
    wipe();
    message.textContent = "";
    content.replaceChildren(...body.filter(Boolean));
    modal(title, panel, buttons, "pt-dialog wide");
  }
  function error(reason) {
    if (!current()) return;
    message.textContent = reason.message;
    $("dialogbody").scrollTop = 0;
  }
  function run(label, glyph, handler) {
    const button = btn(label, glyph, null, "primary");
    button.onclick = async () => {
      if (button.disabled || !current()) return;
      const inputs = [
        ...panel.querySelectorAll("input,select,button"),
        ...$("dialogactions").querySelectorAll("button"),
      ].filter((control) => !control.disabled);
      message.textContent = "";
      inputs.forEach((control) => (control.disabled = true));
      panel.setAttribute("aria-busy", "true");
      try {
        await handler();
      } catch (reason) {
        error(reason);
      } finally {
        inputs.forEach((control) => (control.disabled = false));
        panel.removeAttribute("aria-busy");
      }
    };
    return button;
  }
  const dismiss = () => btn("Cancel", null, closeModal);
  function prompt() {
    const secret = password("password");
    const load = run("Choose file", "folder", async () => {
      const value = secret.value;
      secret.value = "";
      checkPassword(value);
      const result = await ctx.api("project-transfer-open", {
        token,
        password: value,
        confirm: true,
      });
      if (!current() || result.cancelled) return;
      review = result;
      projectTitle = review.suggestedTitle;
      list();
    });
    show(
      "Open project transfer",
      [
        notice(
          "Choose a local .aetherproject file. You’ll review the contents before anything is added.",
        ),
        storage(review),
        field("Transfer password", secret),
        hint("For a complete .aether backup use Restore in the profile picker."),
      ],
      [dismiss(), load],
    );
    secret.focus();
  }
  function list() {
    const incoming = !outgoing;
    const settings = stack(heading(review.title), storage(review));
    if (outgoing) {
      settings.append(
        hint(
          "The project name is included. Choose individual items below. Expand a title to read its text.",
        ),
      );
    } else {
      const { omitted, match } = review;
      if (omitted.chats)
        settings.append(
          hint(count(omitted.chats, "chat") + " omitted because saved history is unavailable."),
        );
      if (omitted.expiredTurns)
        settings.append(
          hint(
            count(omitted.expiredTurns, "turn") +
              " omitted under this profile’s retention setting.",
          ),
        );
      if (match) {
        const menu = select(
          [
            ["new", "Separate project"],
            ["merge", "Add to “" + match.title + "”"],
          ],
          destination,
        );
        menu.id = "pt-destination";
        menu.onchange = () => {
          destination = menu.value;
          operations = [];
          list();
          $("pt-destination").focus();
        };
        settings.append(field("A project with this name exists", menu));
      }
      if (destination === "new") {
        const name = input("New project name", projectTitle);
        Object.assign(name, { id: "pt-title", maxLength: 64, required: true });
        name.oninput = () => {
          projectTitle = name.value;
          name.setCustomValidity(projectTitle.trim() ? "" : "Enter a project name.");
        };
        settings.append(field("New project name", name));
        if (!review.availableProjects)
          settings.append(
            notice(
              "The 16 project slots are full. Use an existing match or free a slot before importing.",
              "folder",
            ),
          );
      } else {
        settings.append(
          hint(
            "Choose each addition. Existing records stay unchanged. Conflicts can be saved as separate copies. Exact duplicates are skipped.",
          ),
        );
      }
      settings.append(
        hint(
          "Expand a title to review its text. All items start skipped. Imported memories require approval here and a separate choice to use in Assistant.",
        ),
      );
    }
    plans = outgoing ? review.items.map(() => ({ op: "include" })) : review.plans[destination];
    const cards = box("pt-items");
    const amount = make("span", "pt-amount");
    amount.setAttribute("aria-live", "polite");
    const next = btn(
      "Review selection",
      "arrow",
      () => {
        if (!current()) return;
        if (incoming && destination === "new" && !requireValid($("pt-title"))) return;
        confirm();
      },
      "primary",
    );
    const refresh = () => {
      operations = controls.map((control, index) => {
        if (!control) return "skip";
        return control.type === "checkbox"
          ? control.checked
            ? plans[index].op
            : "skip"
          : control.value;
      });
      const size = operations.filter((op) => op !== "skip").length;
      amount.textContent = size + " of " + review.items.length + " selected";
      next.disabled = !size || (incoming && destination === "new" && !review.availableProjects);
    };
    controls = review.items.map((item, index) => {
      const plan = plans[index];
      let control = null;
      if (plan.op === "copy")
        control = select(
          [
            ["skip", "Skip"],
            ["copy", "Keep both"],
          ],
          operations[index] || "skip",
        );
      else if (plan.op !== "skip") {
        control = input("", "", "checkbox");
        control.checked = operations[index] === plan.op;
      }
      if (control) {
        control.setAttribute("aria-label", actionText(plan, item.kind) + " · " + itemLabel(item));
        control.onchange = refresh;
      }
      const local =
        plan.op === "copy" && destination === "merge"
          ? localMatch(data, review.match.id, item)
          : null;
      cards.append(itemCard(ctx, item, plan, control, local));
      return control;
    });
    const selected = btn(
      "Select references",
      "check",
      () => {
        controls.forEach((control, index) => {
          if (
            control?.type === "checkbox" &&
            ["note", "file", "brief"].includes(review.items[index].kind)
          )
            control.checked = true;
        });
        refresh();
      },
      "subtle",
    );
    selected.hidden = !review.items.some(
      (item, index) =>
        controls[index]?.type === "checkbox" && ["note", "file", "brief"].includes(item.kind),
    );
    const clear = btn(
      "Clear selection",
      null,
      () => {
        operations = [];
        list();
      },
      "subtle",
    );
    if (!review.items.some((_, i) => controls[i]))
      cards.append(
        hint(
          outgoing
            ? "Add a brief, note, snapshot or memory, or save a completed project chat first."
            : "No items available to add here.",
        ),
      );
    const chatCount = review.items.filter((item) => item.kind === "chat").length;
    const history =
      outgoing && review.history
        ? hint(
            count(chatCount, "chat") +
              " available. Only completed, saved turns in this project are listed. Drafts, failed replies, expired turns and attachments stay out.",
          )
        : null;
    show(
      outgoing ? "Export project" : "Review project transfer",
      [settings, history, box("pt-tools", selected, clear), cards],
      [amount, dismiss(), next],
    );
    refresh();
  }
  function confirm() {
    const selected = review.items.filter((_, index) => operations[index] !== "skip");
    const title = outgoing
      ? review.title
      : destination === "merge"
        ? review.match.title
        : projectTitle.trim();
    const mode = outgoing ? "Saving" : destination === "merge" ? "Adding to" : "Creating";
    const info = box(
      "pt-summary",
      icon("shield", 22),
      stack(heading(mode + " “" + title + "”"), hint(selectionSummary(selected))),
    );
    const details = box("pt-items");
    review.items.forEach((item, index) => {
      if (operations[index] !== "skip")
        details.append(itemCard(ctx, item, plans[index], null, null));
    });
    const secret = password("password"),
      repeat = password("repeat");
    const confirmSave = async () => {
      const value = secret.value;
      const valid = value === repeat.value;
      wipe();
      checkPassword(value);
      if (!valid) throw Error("The passwords do not match.");
      const result = await ctx.api("project-transfer-save", {
        token,
        operations,
        password: value,
        confirm: true,
      });
      if (!current() || result.cancelled) return;
      token = "";
      closeModal();
      toast("Protected project saved. Keep its password separate from the file.");
    };
    const confirmAdd = async () => {
      const result = await ctx.api("project-transfer-apply", {
        token,
        operations,
        destination,
        title,
        confirm: true,
      });
      if (!active()) return;
      const visible = current();
      token = "";
      // Close only the original review before redrawing and restoring focus.
      if (visible) closeModal();
      updated(result, visible);
      if (visible) toast(count(result.added, "item") + " added to “" + title + "”.");
    };
    const submit = outgoing
      ? run("Save encrypted file", "lock", confirmSave)
      : run("Add selected items", "check", confirmAdd);
    const passwordBox = box(
      "pt-passwords",
      field("Transfer password", secret),
      field("Repeat password", repeat),
    );
    show(
      outgoing ? "Confirm project export" : "Confirm additions",
      [
        info,
        outgoing
          ? notice(
              "Check free text for private details. Replies can quote attachments. The file excludes profile settings, model defaults, drafts, API key storage and approvals.",
            )
          : notice(
              "Nothing will be replaced, run or sent. Saved chat dates stay unchanged. No references will be selected for Assistant.",
            ),
        outgoing ? passwordBox : storage(review),
        outgoing
          ? hint(
              "Use a unique password and store it separately. Aether can’t recover it. Choose a new local filename.",
            )
          : null,
        hint(
          count(review.items.length - selected.length, "item") +
            " skipped. Expand selected items below to verify the contents.",
        ),
        details,
      ],
      [btn("Back", "back", list), dismiss(), submit],
    );
    if (outgoing) secret.focus();
  }
  async function begin() {
    show(
      outgoing ? "Export project" : "Open project transfer",
      [hint("Checking saved records…")],
      [dismiss()],
    );
    observer.observe($("dialogbody"), { childList: true });
    observer.observe(dialog, { attributes: true, attributeFilter: ["open"] });
    await transcripts.flush();
    if (!current()) return;
    const request = outgoing ? { mode: "export", project: project.id } : { mode: "open" };
    review = await ctx.api("project-transfer-start", {
      ...request,
      revision: data.revision,
    });
    if (!current()) return cancel(review.token);
    token = review.token;
    timer = setTimeout(() => {
      if (!current()) return;
      closeModal();
      dispose();
      toast("Transfer review expired. Open it again to continue.");
    }, 600000);
    if (outgoing) list();
    else prompt();
  }
  begin().catch(error);
}
