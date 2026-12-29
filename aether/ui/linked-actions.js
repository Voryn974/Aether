// One explicit review for a selected item. This module has no API, clipboard,
// provider, permission or persistence access.
import {
  $,
  box,
  btn,
  chip,
  closeModal,
  editArea,
  field,
  heading,
  hint,
  input,
  make,
  modal,
  row,
  select,
  spacer,
  stack,
  toast,
  tool,
} from "./kit.js";
import { destinations, draftPlan } from "./linked-plan.js";

function excerpt(node) {
  if (!node?.isConnected) return "";
  if (node instanceof HTMLTextAreaElement)
    return node.value.slice(node.selectionStart, node.selectionEnd);
  const range = getSelection();
  if (!range || range.isCollapsed || !node.contains(range.anchorNode) || !node.contains(range.focusNode))
    return "";
  return range.toString();
}

export function initLinkedActions({ active, state, session, snapshot, place }) {
  function review(label, text, { selected, disclosure = "", initial = "", studioOnly = false }) {
    const epoch = session();
    const routes = destinations(active(), state.full).filter(
      ({ id }) => !studioOnly || id === "image" || id === "speech",
    );
    const choices = [["", "Choose a destination…"], ...routes.map((t) => [t.id, t.label])];
    const where = select(choices, initial);
    where.id = "linked-destination";
    const details = hint();
    const content =
      disclosure && text.startsWith(disclosure + "\n\n") ? text.slice(disclosure.length + 2) : text;
    const editor = editArea(content, "Edit the text to use…", Math.max(65536, text.length), 6);
    editor.id = "linked-text";
    const count = hint();
    const previous = make("pre");
    const mode = select([
      ["append", "Append to existing draft"],
      ["replace", "Replace existing draft"],
    ]);
    mode.id = "linked-mode";
    const checked = input("", "", "checkbox");
    checked.id = "linked-replace";
    const confirm = make(
      "label",
      "row linked-confirm",
      checked,
      box("grow", "I agree to replace this unsent text."),
    );
    const existing = stack(row(heading("Existing draft"), mode), previous, confirm);
    existing.classList.add("linked-existing");
    const output = make("pre");
    output.id = "linked-output";
    const result = stack(heading("Exact text for the destination"), output);
    result.classList.add("linked-result");
    const feedback = hint();
    feedback.classList.add("warn");
    feedback.id = "linked-feedback";
    feedback.setAttribute("role", "status");
    const body = box(
      "stack linked-body",
      row(chip(label), selected ? chip("Selected text") : null, spacer(), hint("On this device")),
      field("Destination", where),
      details,
      existing,
      field("Text to use", editor),
      count,
      result,
      feedback,
      box(
        "linked-note",
        "Nothing is sent. Running a model or saving a file or event requires another action.",
      ),
    );
    const submit = btn("Continue", "arrow", commit, "primary");
    submit.id = "linked-apply";
    const current = () => session() === epoch && $("dialog").open && body.isConnected;
    let target, saved;
    function report(message) {
      feedback.textContent = message;
      feedback.hidden = !message;
    }
    function plan() {
      return (
        target &&
        draftPlan(target, saved, editor.value, {
          replace: mode.value === "replace",
          confirmed: checked.checked,
          disclosure,
        })
      );
    }
    function update() {
      const next = plan();
      confirm.hidden = !next?.replacing;
      previous.hidden = !next?.replacing;
      result.hidden = !target || (!saved.text && !disclosure);
      output.textContent = result.hidden ? "" : next.text;
      const length = next?.text.length ?? editor.value.length;
      count.textContent =
        length.toLocaleString() + (next ? " / " + next.limit.toLocaleString() : "") + " characters";
      count.classList.toggle("warn", !!next && length > next.limit);
      report(next?.error || "");
      submit.disabled = !next || !!next.error;
      submit.lastChild.textContent = next?.action || "Continue";
    }
    function selectPanel() {
      target = routes.find((route) => route.id === where.value);
      saved = target ? snapshot(target.id) : {};
      details.hidden = !target;
      details.textContent = target?.info || "";
      existing.hidden = !saved.text;
      previous.textContent = saved.text || "";
      mode.value = "append";
      checked.checked = false;
      update();
    }
    where.onchange = selectPanel;
    mode.onchange = editor.oninput = () => {
      checked.checked = false;
      update();
    };
    checked.onchange = update;
    async function commit() {
      const next = plan();
      if (!current() || !next || next.error || submit.disabled) return;
      const latest = snapshot(target.id);
      if (latest.busy || latest.blocked || latest.text !== saved.text || latest.limit !== saved.limit) {
        selectPanel();
        report("The destination changed. Review the updated draft before continuing.");
        return;
      }
      submit.disabled = true;
      body.inert = true;
      try {
        await place(target.id, next.text, saved.text || "", current);
      } catch (error) {
        if (!current()) return;
        body.inert = false;
        selectPanel();
        report(error.message);
        feedback.scrollIntoView({ block: "nearest" });
      }
    }
    selectPanel();
    modal("Use in another panel", body, [btn("Cancel", null, closeModal), submit], "wide");
    (initial ? editor : where).focus();
  }
  function linked(label, read, { node, disclosure, speech = false, compact = false } = {}) {
    const title = speech ? "Open in speech studio" : "Use in another panel";
    const open = () => {
      if (!button.isConnected || button.disabled || button.closest("[hidden]") || $("dialog").open)
        return;
      const fragment = excerpt(node);
      const selected = !!fragment.trim();
      const value = selected ? fragment : read();
      if (!value?.trim()) return toast("Choose text to use first.");
      review(label, value, { selected, disclosure, initial: speech ? "speech" : "" });
    };
    const button =
      speech || compact
        ? tool(title, speech ? "wave" : "arrow", open)
        : btn("Use in…", "arrow", open, "subtle");
    button.classList.add("linked-action");
    button.setAttribute("aria-haspopup", "dialog");
    button.setAttribute("aria-label", title);
    button.title = title;
    // Prevent a mouse click on the action from first collapsing a selection.
    button.onmousedown = (event) => {
      if (event.button === 0 && excerpt(node)) event.preventDefault();
    };
    return button;
  }
  linked.studio = (text) => review("Project reference", text, { initial: "image", studioOnly: true });
  return linked;
}
