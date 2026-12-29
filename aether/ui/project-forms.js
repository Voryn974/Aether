import {
  $,
  btn,
  box,
  stack,
  row,
  input,
  select,
  hint,
  field,
  editArea,
  notice,
  modal,
  closeModal,
  make,
  commitButton,
  toast,
  requireValid,
} from "./kit.js";
import { makeEffort } from "./effort.js";
import { modelChoices, projectModelLabel, referencePrefix } from "./project-context.js";

function cancel() {
  return btn("Cancel", null, closeModal);
}

function titleField(place, value) {
  const name = input(place, value || "");
  name.maxLength = 64;
  name.required = true;
  return name;
}

// A confirmed write owns a snapshot. Keep its text selectable and the dialog
// dismissible, without letting later edits disappear when the write completes.
function lockDuringSave(save, textFields, controls = []) {
  return async (request) => {
    const enabled = controls.filter((control) => !control.disabled);
    for (const text of textFields) text.readOnly = true;
    for (const control of enabled) control.disabled = true;
    try {
      return await save(request);
    } finally {
      for (const text of textFields) text.readOnly = false;
      for (const control of enabled) control.disabled = false;
    }
  };
}

export function projectEditor(ctx, project, save, storage, next = null) {
  const name = titleField("Project name", project?.title);
  const brief = editArea(project?.brief || "", "Purpose, background or constraints…", 2400, 4);
  const choices = modelChoices(ctx);
  const initial = project?.model;
  const missing =
    initial &&
    !choices.some((entry) => entry.provider === initial.provider && entry.model === initial.model);
  if (missing) choices.push(initial);
  const index = choices.findIndex(
    (entry) => entry.provider === initial?.provider && entry.model === initial?.model,
  );
  const models = select(
    [
      ["", "No default · choose in Assistant"],
      ...choices.map((entry, i) => [
        String(i),
        projectModelLabel(ctx, entry) + (missing && entry === initial ? " · Unavailable" : ""),
      ]),
    ],
    index < 0 ? "" : String(index),
  );
  const effort = makeEffort(ctx);
  const persist = lockDuringSave(save, [name, brief], [
    models,
    ...effort.root.querySelectorAll("input"),
  ]);
  const selected = () => (models.value === "" ? null : choices[Number(models.value)]);
  const update = () => {
    const choice = selected();
    effort.root.hidden = !choice || (missing && choice === initial);
    effort.set(
      choice?.provider,
      choice?.model,
      Number(models.value) === index ? initial?.effort : "default",
    );
  };
  models.onchange = update;
  update();
  const body = stack(
    next ? hint(next.detail) : null,
    field("Project name", name),
    field("Brief · optional", brief),
    field("Default chat model", models),
    effort.root,
    hint(
      "Opening a project chat selects this model if available. Connect a provider, scan a local runtime or start a downloaded model separately.",
    ),
    storage(),
  );
  modal(project ? "Edit project" : "New project", body, [
    cancel(),
    commitButton(next?.label || (project ? "Save changes" : "Create project"), "check", async () => {
      if (!requireValid(name)) return;
      const choice = selected();
      const id = await persist({
        op: "save-project",
        id: project?.id || "",
        title: name.value.trim(),
        brief: brief.value.trim(),
        model:
          missing && choice === initial
            ? initial
            : choice && { provider: choice.provider, model: choice.model, effort: effort.value() },
      });
      if (id && next) await next.run(id);
    }),
  ]);
  name.focus();
}

export function sourceEditor(project, source, save, storage) {
  const file = source.kind === "file";
  const name = titleField(file ? "Example.md" : "Note title", source.title);
  const text = editArea(source.text || "", "Plain text…", 32768, 10);
  const persist = lockDuringSave(save, [name, text]);
  text.required = true;
  const size = hint("");
  const measure = () => {
    const bytes = new TextEncoder().encode(text.value).length;
    size.textContent = bytes.toLocaleString() + " / 32,768 UTF-8 bytes";
    size.classList.toggle("bad", bytes > 32768);
  };
  text.oninput = measure;
  measure();
  modal(
    file ? "Review text snapshot" : source.id ? "Edit note" : "New note",
    stack(
      hint(
        project.title + (file ? " · Aether saves this copy. The original file stays unchanged." : ""),
      ),
      field(file ? "Filename · up to 64 characters" : "Note title", name),
      field("Text", text),
      size,
      storage(),
    ),
    [
      cancel(),
      commitButton(file ? "Save snapshot" : "Save note", "check", async () => {
        if (!requireValid(name, text)) return;
        if (name.value.trim().length > 64) return toast("Shorten the filename to 64 characters.");
        await persist({
          op: "save-source",
          project: project.id,
          id: source.id || "",
          kind: source.kind,
          title: name.value.trim(),
          text: text.value,
        });
      }),
    ],
    "wide",
  );
  (file ? text : name).focus();
}

export function memoryEditor(data, memory, save, storage, answer = "") {
  const scope = select(
    [["", "General · available in any chat"], ...data.projects.map((p) => [p.id, "Only in " + p.title])],
    memory.project,
  );
  const text = editArea(memory.text || "", "A short detail worth remembering…", 800, 5);
  text.required = true;
  const length = hint("");
  const measure = () => {
    length.textContent = text.value.length + " / 800 characters";
    length.classList.toggle("bad", text.value.length > 800);
  };
  text.oninput = measure;
  measure();
  const body = stack();
  if (answer) {
    const original = editArea(answer, "", answer.length, 6);
    original.readOnly = true;
    const excerpt = btn("Use selection", "clip", () => {
      const part = original.value.slice(original.selectionStart, original.selectionEnd).trim();
      if (!part || part.length > 800) return toast("Select up to 800 characters from the reply.");
      text.value = part;
      measure();
      text.focus();
    });
    body.append(field("Select an excerpt of the model reply", original), row(excerpt));
  }
  body.append(
    field("Approved memory", text),
    length,
    field("Available in", scope),
    notice(
      "Check facts and remove sensitive details. Saving a memory leaves it out of prompts until you choose it for a message.",
    ),
    storage(),
  );
  modal(memory.id ? "Edit memory" : "Approve a memory", body, [
    cancel(),
    commitButton("Approve & save", "check", async () => {
      if (!requireValid(text)) return;
      if (text.value.length > 800) return toast("Shorten the memory to 800 characters.");
      await save({
        op: "approve-memory",
        id: memory.id || "",
        project: scope.value,
        text: text.value.trim(),
      });
    }),
  ]);
  if (!answer) text.focus();
}

export function contextEditor({ project, items, chosen, allowCloud, limit, apply, manage }) {
  const list = box("reference-list");
  const rows = items.map((item, index) => {
    const mark = input("", "", "checkbox");
    mark.checked = chosen.includes(item.id);
    const type = { note: "Note", file: "File snapshot", brief: "Brief", memory: "Memory" }[item.kind];
    // Keep Tab announcements short. Full reference text is still available in
    // the reading order and in the exact preview, including for long files.
    const length = item.text.length.toLocaleString() + " characters";
    const name = item.kind === "note" || item.kind === "file" ? item.title + " · " + type : item.title;
    mark.setAttribute("aria-label", name + " · " + length + " · " + (index + 1) + " of " + items.length);
    const label = box("grow", make("strong", "", item.title), hint(type + " · " + length));
    list.append(
      make("label", "reference-choice", mark, label, make("span", "reference-excerpt", item.text)),
    );
    return { mark, item };
  });
  const cloud = input("", "", "checkbox");
  cloud.checked = allowCloud && chosen.length > 0;
  const selected = () => rows.filter(({ mark }) => mark.checked).map(({ item }) => item);
  const preview = make("pre", "reference-text");
  const summary = make("summary");
  const details = make("details", "reference-details", summary, preview);
  const warning = hint(
    "These references fill the " +
      limit.toLocaleString() +
      "-character limit. Choose fewer or shorten them in Projects.",
  );
  warning.classList.add("warn");
  const accept = btn(
    "Apply once",
    "check",
    () => {
      apply(
        selected().map((item) => item.id),
        cloud.checked,
      );
      closeModal();
      $("prompt").focus();
    },
    "primary",
  );
  const render = () => {
    const selection = selected();
    const prefix = referencePrefix(selection);
    cloud.disabled = !selection.length;
    summary.textContent = "Preview exact added text · " + prefix.length.toLocaleString() + " characters";
    preview.textContent = prefix;
    details.hidden = !selection.length;
    warning.hidden = prefix.length < limit;
    accept.disabled = !warning.hidden || (!selection.length && !chosen.length);
    accept.lastChild.textContent = selection.length ? "Apply once" : "Remove all";
  };
  for (const { mark } of rows)
    mark.onchange = () => {
      cloud.checked = false;
      render();
    };
  render();
  const body = stack(
    hint(
      (project?.title || "No project") +
        " · Choose references for your next typed message only. The project name and filenames stay here.",
    ),
    items.length
      ? list
      : notice(
          "Add a project brief, text snapshot, note or approved memory in Projects to use it here.",
          "folder",
        ),
  );
  if (items.length)
    body.append(
      details,
      warning,
      make(
        "label",
        "row reference-cloud",
        cloud,
        make("span", "", "Allow cloud review for these items"),
      ),
      hint(
        "Off keeps these references local. If a cloud model is selected, you must still review and approve the request.",
      ),
    );
  modal(
    "Project & memory",
    body,
    [btn("Manage projects", "folder", manage), cancel(), items.length ? accept : null],
    "wide",
  );
}
