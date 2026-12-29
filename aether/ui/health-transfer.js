// The native file control supplies one File. Only encrypted bytes and the
// separately entered key travel to the local desktop service, never a path.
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
  problem,
  row,
  select,
  spacer,
  stack,
  toast,
} from "./kit.js";
import { capitalize, pretty } from "./dates.js";
import { icon } from "./icons.js";

const maximum = 65536 + 12 + 16;
const dateText = (day) => pretty(day, { month: "short", day: "numeric", year: "numeric" });
const count = (n, name) => n + " " + name + (n === 1 ? "" : "s");

async function encodedPacket(file) {
  let raw;
  try {
    raw = new Uint8Array(await file.arrayBuffer());
  } catch {
    throw Error("Choose a readable transfer on this device.");
  }
  if (raw.length !== file.size) throw Error("The selected file changed. Choose it again.");
  let binary = "";
  for (let offset = 0; offset < raw.length; offset += 8192)
    binary += String.fromCharCode(...raw.subarray(offset, offset + 8192));
  return btoa(binary);
}

function discard(ctx, review) {
  // A late dismissal can only release its own review. Closing the workspace
  // clears all reviews even when this last best-effort request cannot run.
  ctx.api("planner-health-discard", { review }).catch(() => {});
}

function lifetime(ctx, anchor, contents, seconds, cleanup) {
  let open = true;
  function live() {
    return (
      open &&
      ctx.isCurrent() &&
      !ctx.root.hidden &&
      anchor.isConnected &&
      !!contents.closest("dialog[open]")
    );
  }
  function dispose() {
    if (!open) return;
    open = false;
    observer.disconnect();
    clearTimeout(timeout);
    cleanup();
    if (contents.closest("dialog[open]")) closeModal();
  }
  const timeout = setTimeout(() => {
    const current = live();
    dispose();
    if (current) toast("Transfer review expired. Choose the file again.");
  }, seconds * 1000);
  const observer = new MutationObserver(() => {
    if (!live()) dispose();
  });
  observer.observe($("dialog"), {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["open"],
  });
  observer.observe(ctx.root, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["hidden"],
  });
  return live;
}

function unlock(ctx, anchor, file, onSaved) {
  const key = input("43 characters", "", "password");
  key.id = "health-key";
  key.autocapitalize = "off";
  const status = hint("Enter the separate key displayed by your phone.");
  status.setAttribute("role", "status");
  const body = stack(
    box("health-file", icon("lock"), make("strong", "", file.name)),
    field("Transfer key", key),
    status,
    hint(
      "Aether opens this file locally and clears the key field immediately. Nothing is saved until you review and import.",
    ),
  );
  function valid() {
    return /^[A-Za-z0-9_-]{43}$/.test(key.value);
  }
  function feedback() {
    open.disabled = !valid() || key.disabled;
    status.textContent = !key.value
      ? "Enter the separate key displayed by your phone."
      : valid()
        ? "Ready for local review."
        : "Use exactly 43 letters, digits, hyphens or underscores.";
  }
  const open = btn(
    "Review transfer",
    "shield",
    async () => {
      if (!live() || key.disabled || !valid()) return;
      open.disabled = key.disabled = true;
      status.textContent = "Opening locally…";
      try {
        const packet = await encodedPacket(file);
        if (!live()) return;
        const request = ctx.api("planner-health-preview", { key: key.value, packet });
        key.value = "";
        const response = await request;
        if (!live()) return discard(ctx, response.review);
        review(ctx, anchor, response, onSaved);
      } catch (error) {
        if (!live()) return;
        key.value = "";
        key.disabled = false;
        key.focus();
        status.textContent = error.message;
      }
    },
    "primary",
  );
  key.oninput = feedback;
  key.onkeydown = (event) => {
    if (event.key === "Enter" && !event.isComposing) open.click();
  };
  feedback();
  modal("Open phone transfer", body, [btn("Cancel", null, closeModal), open]);
  const live = lifetime(ctx, anchor, body, 600, () => {
    key.value = "";
    file = null;
  });
  key.focus();
}

function description(item) {
  if (item.kind === "workout")
    return [
      capitalize(item.type),
      item.done ? "Completed" : "Planned",
      item.minutes ? item.minutes + " min" : "Duration unknown",
      item.distance ? item.distance + " " + item.distanceUnit : "",
    ]
      .filter(Boolean)
      .join(" · ");
  return (
    [
      item.sleep && "Sleep " + Math.floor(item.sleep / 60) + "h " + (item.sleep % 60) + "m",
      item.hr && "Resting HR " + item.hr + " bpm",
      item.hrv && "HRV " + item.hrv + " ms",
      item.energy && "Energy " + item.energy + "/5",
      item.stress && "Stress " + item.stress + "/5",
    ]
      .filter(Boolean)
      .join(" · ") || "No readings"
  );
}

const labels = {
  new: "New",
  conflict: "Review match",
  matched: "Already recorded",
  repeat: "Repeated in file",
  crowded: "Too many matches",
};
function operationLabel(record, action) {
  switch (action) {
    case "skip":
      return "Skip";
    case "add":
      return record.matches.length ? "Add separately" : "Add";
    case "fill":
      return "Fill missing readings";
    case "use":
      return "Use phone readings";
    default: {
      const index = Number(action.slice(7));
      return (record.matches[index].done ? "Update local " : "Complete plan ") + (index + 1);
    }
  }
}

function choiceCard(record, index, update) {
  const entry = record.incoming;
  const selectable = record.choices.length > 0;
  const title = (entry.name || "Recovery") + " · " + dateText(entry.day);
  const chooser = select(
    ["skip", ...record.choices].map((action) => [action, operationLabel(record, action)]),
  );
  chooser.setAttribute("aria-label", "Record " + (index + 1) + " · " + title);
  chooser.onchange = update;
  chooser.hidden = !selectable;
  const summary = make("strong", "health-decision");
  const main = box(
    "health-record",
    box(
      "health-record-head",
      make("strong", "grow", title),
      chip(labels[record.state]),
      chooser,
      summary,
    ),
    box("health-metrics", hint("Phone"), make("span", "", description(entry))),
  );
  main.dataset.row = String(index);
  main.dataset.state = record.state;
  for (const [i, local] of record.matches.entries()) {
    main.append(
      box(
        "health-metrics",
        hint("Local " + (i + 1)),
        make(
          "span",
          "",
          (local.name && local.name !== entry.name ? local.name + " · " : "") + description(local),
        ),
      ),
    );
  }
  if (record.multiple && record.state === "conflict")
    main.append(
      hint(
        entry.kind === "workout"
          ? "This file includes similar sessions. Check whether they were separate workouts."
          : "This file has different readings on the same date. Choose only one.",
      ),
    );
  if (record.matches.length > 1)
    main.append(
      hint(
        "Unsure which session to update? Skip this row and check notes and strength details in Workouts.",
      ),
    );
  if (record.state === "crowded") main.append(hint("Compare these sessions manually in Workouts."));
  return { main, chooser, summary, record };
}

function review(ctx, anchor, preview, onSaved) {
  const { rows, source, seconds, review: token } = preview;
  const provider = source === "ios" ? "iPhone" : "Android";
  let approved = false;
  let saving = false;
  let confirming = false;
  const records = rows.map((record, i) => choiceCard(record, i, refresh));
  const newRows = records.filter((row) => row.record.state === "new");
  const conflicts = records.filter((row) => row.record.state === "conflict");
  const intro = hint();
  const instruction = hint(
    "Select what to import. Exact matches and repeated rows are skipped. Local notes and strength details stay in place.",
  );
  const help = stack(intro, instruction);
  if (conflicts.some((r) => r.record.matches.length && r.record.incoming.kind === "workout"))
    help.append(
      hint(
        "Updating a workout marks it completed. Only recorded phone minutes and distance replace existing values.",
      ),
    );
  if (conflicts.some((r) => r.record.matches.length && r.record.incoming.kind === "recovery"))
    help.append(
      hint(
        "Choose “Fill missing readings” to keep local values or “Use phone readings” to replace only the values supplied by the phone.",
      ),
    );
  const filter = select([
    ["all", "All · " + rows.length],
    ["new", "New · " + newRows.length],
    ["conflict", "Review matches · " + conflicts.length],
    ["selected", "Selected"],
  ]);
  filter.setAttribute("aria-label", "Show transfer records");
  filter.onchange = refresh;
  const addNew = btn("Select new", "check", () => {
    for (const { chooser } of newRows) chooser.value = "add";
    filter.value = "all";
    refresh();
  });
  const clear = btn(
    "Clear choices",
    "undo",
    () => {
      for (const { chooser } of records) chooser.value = "skip";
      filter.value = "all";
      refresh();
    },
    "subtle",
  );
  const bar = box("health-toolbar", filter, spacer(), addNew, clear);
  const status = hint();
  status.setAttribute("role", "status");
  const empty = hint("No records match this filter.");
  const body = box("stack health-body", help, bar, empty, ...records.map((r) => r.main));
  const cancel = btn("Cancel", null, closeModal);
  const back = btn("Back", "back", () => page(false));
  const next = btn("Review selected", "right", () => page(true), "primary");
  const save = btn("Import", "check", submit, "primary");
  function totals() {
    const targets = new Set();
    let updates = 0,
      added = 0,
      issue = "";
    for (const { chooser, record } of records) {
      const action = chooser.value;
      if (action === "skip") continue;
      if (action === "add") added++;
      else updates++;
      if (record.incoming.kind === "recovery") {
        const target = record.incoming.day;
        if (targets.has(target)) issue = "Choose one recovery entry per day.";
        targets.add(target);
      } else if (action !== "add") {
        const target = record.group + ":" + action;
        if (targets.has(target)) issue = "Choose each local workout only once.";
        targets.add(target);
      }
    }
    return { added, updates, issue };
  }
  function refresh() {
    const { added, updates, issue } = totals();
    const selected = added + updates;
    const remaining = rows.length - selected;
    let shown = 0;
    for (const { main, chooser, summary, record } of records) {
      const picked = chooser.value !== "skip";
      const visible =
        filter.value === "all" ||
        filter.value === record.state ||
        (filter.value === "selected" && picked);
      main.hidden = confirming ? !picked : !visible;
      if (!main.hidden) shown++;
      main.classList.toggle("picked", picked);
      chooser.hidden = confirming || !record.choices.length;
      chooser.disabled = confirming;
      summary.hidden = !confirming;
      if (confirming) summary.textContent = operationLabel(record, chooser.value);
    }
    empty.hidden = !!shown;
    status.textContent =
      issue || [added + " new", updates + " updates", remaining + " skipped"].join(" · ");
    status.classList.toggle("warn", !!issue);
    addNew.disabled = !newRows.some(({ chooser }) => chooser.value !== "add");
    clear.disabled = !selected;
    next.disabled = !selected || !!issue || saving;
    save.disabled = next.disabled;
    save.textContent = "Import " + selected;
    back.disabled = saving;
    cancel.disabled = saving;
  }
  function page(final) {
    if (saving) return;
    confirming = final;
    bar.hidden = final;
    instruction.hidden = final;
    intro.textContent = final
      ? "Check the selected changes below. Import saves them together in your local planner."
      : provider + " · " + count(rows.length, "record") + " · This local review expires in 10 minutes.";
    refresh();
    modal(
      final ? "Confirm phone import" : "Review phone records",
      body,
      [status, spacer(), final ? back : cancel, final ? save : next],
      "wide health-review",
    );
    $("dialogbody").scrollTop = 0;
    (final ? back : filter).focus({ preventScroll: true });
  }
  async function submit() {
    if (!live() || saving || !confirming) return;
    saving = true;
    refresh();
    const choices = records.map(({ chooser }) => chooser.value);
    try {
      const result = await ctx.api("planner-health-import", { review: token, choices, confirm: true });
      approved = true;
      if (!live()) return;
      closeModal();
      toast(result.added + " added · " + result.updated + " updated");
      await onSaved(result);
    } catch (error) {
      if (live()) problem(error);
    } finally {
      saving = false;
      if (live()) refresh();
    }
  }
  page(false);
  const live = lifetime(ctx, anchor, body, seconds, () => {
    if (!approved) discard(ctx, token);
    rows.length = records.length = 0;
    body.replaceChildren();
  });
}

export function transferPanel(ctx, onSaved) {
  const file = input("", "", "file");
  file.accept = ".aetherhealth";
  file.id = "health-packet";
  file.hidden = true;
  const choose = btn("Choose transfer", "file", () => file.click(), "primary");
  file.onchange = () => {
    const chosen = file.files.length === 1 ? file.files[0] : null;
    file.value = "";
    if (!chosen || !file.isConnected || !ctx.canOpen()) return;
    if (!/\.aetherhealth$/i.test(chosen.name) || chosen.size <= 28 || chosen.size > maximum)
      return toast("Choose one encrypted .aetherhealth file up to 65,564 bytes.");
    unlock(ctx, file, chosen, onSaved);
  };
  return box(
    "iv-panel iv-phone",
    icon("lock", 23),
    box(
      "iv-detail",
      heading("Encrypted phone transfer"),
      make(
        "span",
        "iv-muted",
        "Choose a .aetherhealth file from your phone. Enter the separate key, compare each record and confirm what to keep.",
      ),
    ),
    file,
    choose,
  );
}
