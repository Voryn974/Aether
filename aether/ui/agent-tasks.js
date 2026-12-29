import {
  box,
  btn,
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
  stack,
  tool,
} from "./kit.js";
import { icon } from "./icons.js";

function editNote(role, repaint, restoreFocus) {
  const note = editArea(role.note || "", "Remember to check…", 600, 5);
  note.id = "act-note";
  const save = btn(
    "Save note",
    "check",
    () => {
      role.note = note.value.trim();
      closeModal();
      repaint();
    },
    "primary",
  );
  save.id = "act-note-save";
  modal(
    "Note for " + role.name,
    stack(
      field("Personal note", note),
      hint(
        "Only you see this note in Activity. It is never sent to a model. Save an empty note to remove it.",
      ),
    ),
    [btn("Cancel", null, closeModal), save],
  );
  // A task can finish and replace the opener while the dialog is open.
  // Check ownership before the shared dialog clears its contents on close.
  const dialog = note.closest("dialog");
  function returnToNote() {
    if (dialog.open && note.isConnected) return; // Late close from a previous dialog.
    dialog.removeEventListener("close", returnToNote, true);
    if (!dialog.open && note.isConnected) restoreFocus(dialog);
  }
  dialog.addEventListener("close", returnToNote, true);
  note.focus();
}

const category = (role, state) =>
  role.job
    ? "active"
    : role.error || role.stopped
      ? "review"
      : state === "Draft ready"
        ? "done"
        : role.task.trim()
          ? "ready"
          : "idle";

// This is the only view that joins transient activity IDs to an agent's real
// task and private note. The header and finished log never record either.
export function agentTasks({ activity, spaces, status, badge, cancel, open, provider }) {
  const body = box("act-board scroll"),
    content = box("act-content");
  const search = input("Find an agent, task or note");
  search.type = "search";
  search.id = "act-search";
  search.setAttribute("aria-label", "Find an agent, task or note");
  const groups = select([["", "All workspaces"], ...spaces.map((s, i) => [String(i), s.name])]);
  groups.id = "act-groups";
  groups.setAttribute("aria-label", "Filter by workspace");
  const filter = select([
    ["", "All statuses"],
    ["active", "In progress"],
    ["ready", "Task ready"],
    ["done", "Draft ready"],
    ["review", "Needs attention"],
    ["idle", "Idle"],
  ]);
  filter.id = "act-filter";
  filter.setAttribute("aria-label", "Filter by agent status");
  const result = box("act-list"),
    operations = box("act-ops"),
    archive = box("act-archive");
  const count = make("span", "act-total");
  count.setAttribute("role", "status");
  const section = box("act-heading", make("h2", "", "Agent activity"), count);
  content.append(
    section,
    hint("Tasks and private notes across this session. Closing or locking the workspace clears them."),
    operations,
    box("act-controls", search, groups, filter),
    result,
    archive,
  );
  body.append(content);

  function restoreControl(key, reveal) {
    if (!body.getClientRects().length || document.querySelector("dialog[open]")) return;
    // Editing a note can remove the last match for the current search.
    const target =
      Array.from(result.querySelectorAll("[data-focus]")).find(
        (button) => button.dataset.focus === key,
      ) ?? search;
    target.focus({ preventScroll: true });
    if (reveal || target === search) target.scrollIntoView({ block: "nearest", inline: "nearest" });
  }

  function card({ role, group, state, kind, current }) {
    const model = role.target,
      source = model && provider(model.provider);
    const jump = btn("Open agent", "side", () => open(group, role), "subtle");
    jump.dataset.focus = "open-" + role.id;
    jump.setAttribute("aria-label", "Open " + role.name + " in " + group.name);
    const note = tool((role.note ? "Edit" : "Add") + " note for " + role.name, "edit", () =>
      editNote(role, paint, (dialog) => {
        const active = document.activeElement;
        if (
          active === document.body ||
          dialog.contains(active) ||
          active?.dataset.focus === note.dataset.focus
        )
          restoreControl(note.dataset.focus, true);
      }),
    );
    note.classList.add("act-note");
    note.dataset.focus = "note-" + role.id;
    const title = box(
      "act-title",
      badge(role),
      box("act-identity", make("strong", "", role.name), hint(group.name)),
    );
    const progress = box(
      "act-state",
      make("span", "act-phase", state),
      current ? activity.time(current) : null,
    );
    const buttons = row(jump, note);
    if (role.job) {
      const stop = btn("Stop", "stop", () => cancel(role), "danger");
      stop.dataset.focus = "stop-" + role.id;
      stop.setAttribute("aria-label", "Stop " + role.name);
      buttons.append(stop);
    }
    const task = role.task.trim();
    const modelName = source
      ? source.name + " · " + model.label + (source.local ? " · Local" : " · Cloud")
      : "Choose a model";
    const description = box(
      "act-description",
      make("p", task ? "act-task" : "act-brief", task || role.brief),
      role.note ? box("act-memo", icon("edit", 14), make("span", "", role.note)) : null,
      hint(modelName),
    );
    const block = make("article", "act-role", title, progress, description, buttons);
    block.dataset.kind = kind;
    block.dataset.role = role.id;
    return block;
  }

  function paint() {
    const active = document.activeElement;
    const focus = result.contains(active) && active.dataset.focus;
    // Preserve an intentional scroll away from the focused row during background updates.
    const bounds = focus && active.getBoundingClientRect();
    const viewport = focus && body.getBoundingClientRect();
    const visibleFocus = focus && bounds.bottom > viewport.top && bounds.top < viewport.bottom;
    const running = activity.log.running(),
      byRole = new Map(running.map((item) => [item.roleId, item]));
    const roster = spaces.flatMap((group, index) =>
      group.roles.map((role) => {
        const current = byRole.get(role.id),
          state = current?.state || status(role);
        return { role, group, index, state, current, kind: category(role, state) };
      }),
    );
    const lookup = new Map(
      roster.map(({ role, group }) => [
        role.id,
        { name: role.name, group: group.name, open: () => open(group, role) },
      ]),
    );
    const needle = search.value.trim().toLocaleLowerCase();
    const order = ["active", "review", "ready", "done", "idle"];
    const visible = roster
      .filter(
        ({ role, group, index, kind }) =>
          (!groups.value || groups.value === String(index)) &&
          (!filter.value || kind === filter.value) &&
          (!needle ||
            [role.name, group.name, role.task.trim() || role.brief, role.note, role.target?.label].some(
              (s) => s?.toLocaleLowerCase().includes(needle),
            )),
      )
      .sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind));
    const other = running.filter((item) => !item.roleId);
    const busy = running.length - other.length;
    count.textContent = busy + " active · " + visible.length + " of " + roster.length + " agents";
    operations.replaceChildren();
    if (other.length)
      operations.append(
        heading("Running in other tools"),
        ...other.map((item) => activity.itemRow(item)),
      );
    result.replaceChildren(...visible.map(card));
    if (!visible.length)
      result.append(
        box(
          "act-blank",
          icon("agents", 26),
          heading(roster.length ? "No matching agents" : "Add an agent to start"),
          roster.length
            ? btn("Clear filters", null, () => {
                search.value = groups.value = filter.value = "";
                paint();
                search.focus();
              })
            : hint("Choose Add agent above, then give it a task and select a model."),
        ),
      );
    archive.replaceChildren();
    const recent = activity.recent((id) => lookup.get(id));
    if (recent) archive.append(recent);
    if (focus) restoreControl(focus, visibleFocus);
    activity.tick();
  }
  search.oninput = groups.onchange = filter.onchange = paint;
  return { body, paint };
}
