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

function discard(ctx, token) {
  // A late dismissal can only release its own review. Closing the workspace
  // clears all reviews even when this last best-effort request cannot run.
  ctx.api("planner-health-discard", { review: token }).catch(() => {});
}

function lifetime(ctx, anchor, contents, seconds, cleanup, message) {
  let open = true;
  const expires = Date.now() + seconds * 1000;
  function visible() {
    return (
      open &&
      ctx.isCurrent() &&
      !ctx.root.hidden &&
      anchor.isConnected &&
      !!contents.closest("dialog[open]")
    );
  }
  function live() {
    if (open && Date.now() >= expires) expire();
    return visible();
  }
  function dispose() {
    if (!open) return;
    open = false;
    observer.disconnect();
    clearTimeout(timeout);
    window.removeEventListener("focus", live);
    cleanup();
    if (contents.closest("dialog[open]")) closeModal();
  }
  function expire() {
    const current = visible();
    dispose();
    if (current) toast(message || "Transfer review expired. Choose the file again.");
  }
  const timeout = setTimeout(expire, seconds * 1000);
  // A native file picker or suspend can delay timers. Recheck on return and before every action.
  window.addEventListener("focus", live);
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

function packetPicker(id, onChoice) {
  const file = input("", "", "file");
  file.id = id;
  file.accept = ".aetherhealth";
  file.hidden = true;
  file.onchange = () => {
    const chosen = file.files.length === 1 ? file.files[0] : null;
    file.value = "";
    if (!chosen || !file.isConnected) return;
    const valid = /\.aetherhealth$/i.test(chosen.name) && chosen.size > 28 && chosen.size <= maximum;
    onChoice(valid ? chosen : null);
  };
  return file;
}

const invalidFile = "Choose one encrypted .aetherhealth file up to 65,564 bytes.";

// The planner owns one pending preview. A dismissed request can still be crossing
// the desktop bridge. Dispatch its successor only after that request settles.
let pendingPreview = Promise.resolve();
function previewInOrder(ctx, live, key, packet) {
  const preview = pendingPreview.then(() => {
    if (!live()) return null;
    const response = ctx.api("planner-health-preview", { key: key.value, packet });
    key.value = "";
    return response;
  });
  // Never retain the result, and let a retry follow a rejected preview.
  pendingPreview = preview.then(
    () => undefined,
    () => undefined,
  );
  return preview;
}

function unlock(ctx, anchor, file, onSaved) {
  const keyFirst = !file;
  const key = input("43 characters", "", "password");
  key.id = "health-key";
  key.autocapitalize = "off";
  const status = hint("Enter the separate key displayed by your phone.");
  status.setAttribute("role", "status");
  const name = make("strong", "", file?.name || "No file selected");
  const picker = packetPicker("health-key-file", (choice) => {
    if (!live() || key.disabled || !keyFirst) return;
    file = choice;
    name.textContent = file?.name || "No file selected";
    feedback();
    if (!file) status.textContent = invalidFile;
    (open.disabled ? key : open).focus();
  });
  const choose = btn("Choose file", "file", () => {
    if (live() && !key.disabled) picker.click();
  });
  const show = btn(
    "Show key",
    null,
    () => {
      if (!live() || key.disabled) return;
      show.focus();
      reveal(key.type === "password");
    },
    "subtle",
  );
  function reveal(visible) {
    key.type = visible ? "text" : "password";
    show.textContent = visible ? "Hide key" : "Show key";
  }
  const hide = () => reveal(false);
  show.onblur = hide;
  window.addEventListener("blur", hide);
  const fileBox = box(
    "health-file",
    icon("lock"),
    name,
    keyFirst ? picker : null,
    keyFirst ? choose : null,
  );
  const body = stack(
    keyFirst
      ? hint(
          "Enter and check the key before leaving the phone app. Then move only the file to this computer. This dialog clears the key after five minutes.",
        )
      : fileBox,
    field("Transfer key", key),
    row(status, spacer(), show),
    keyFirst ? fileBox : null,
    hint(
      "Review opens the file locally and clears the key. Nothing is saved until you confirm the import.",
    ),
  );
  function valid() {
    // Canonical unpadded Base64URL for 32 bytes. The final symbol has two unused bits.
    return /^[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]$/.test(key.value);
  }
  function feedback() {
    open.disabled = !valid() || key.disabled || !file;
    choose.disabled = !valid() || key.disabled;
    if (!key.value) status.textContent = "Enter the separate key displayed by your phone.";
    else if (!/^[A-Za-z0-9_-]{43}$/.test(key.value))
      status.textContent = "Use exactly 43 letters, digits, hyphens or underscores.";
    else if (!valid()) status.textContent = "Check the last character against your phone.";
    else
      status.textContent = file
        ? "Ready for local review."
        : "Choose the matching file from your phone.";
  }
  const open = btn(
    "Review transfer",
    "shield",
    async () => {
      if (!live() || key.disabled || !valid() || !file) return;
      reveal(false);
      show.disabled = choose.disabled = open.disabled = key.disabled = true;
      status.textContent = "Opening locally…";
      try {
        const packet = await encodedPacket(file);
        if (!live()) return;
        const response = await previewInOrder(ctx, live, key, packet);
        if (!response) return;
        if (!live()) return discard(ctx, response.review);
        review(ctx, anchor, response, onSaved);
      } catch (error) {
        if (!live()) return;
        key.value = "";
        show.disabled = key.disabled = false;
        key.focus();
        status.textContent =
          error.message +
          (keyFirst ? " If the phone key is gone, make a new export and choose its new file." : "");
      }
    },
    "primary",
  );
  key.oninput = feedback;
  key.onkeydown = (event) => {
    if (event.key === "Enter" && !event.isComposing) open.click();
  };
  feedback();
  modal(keyFirst ? "Enter key first" : "Open phone transfer", body, [
    btn("Cancel", null, closeModal),
    open,
  ]);
  const live = lifetime(
    ctx,
    anchor,
    body,
    keyFirst ? 300 : 600,
    () => {
      window.removeEventListener("blur", hide);
      key.value = "";
      file = null;
    },
    "The key was cleared. Open the transfer again to continue.",
  );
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
  if (entry.kind === "workout" && record.matches.length && record.choices.join() === "add")
    main.append(
      hint("You may already have this workout. Add it only if it was a separate session."),
    );
  else if (record.matches.length > 1)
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
  const newRows = records.filter((entry) => entry.record.state === "new");
  const conflicts = records.filter((entry) => entry.record.state === "conflict");
  const intro = hint();
  const instruction = hint(
    "Select what to import. Exact matches and repeated rows are skipped. Local notes and strength details stay in place.",
  );
  const help = stack(intro, instruction);
  if (rows.some(({ incoming }) => incoming.kind === "recovery" && incoming.sleep)) {
    const dates =
      source === "ios"
        ? "iPhone sleep is split at local midnight."
        : "Android sleep uses the date the session started.";
    help.append(
      hint(
        dates +
          " Manual entries use the wake date. Check adjacent days to avoid counting the same night twice.",
      ),
    );
  }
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
  const file = packetPicker("health-packet", (chosen) => {
    if (!ctx.canOpen()) return;
    if (!chosen) return toast(invalidFile);
    unlock(ctx, file, chosen, onSaved);
  });
  const choose = btn("Choose transfer", "file", () => file.click(), "primary");
  const keyFirst = btn("Enter key first", "key", () => {
    if (ctx.canOpen()) unlock(ctx, file, null, onSaved);
  });
  return box(
    "iv-panel iv-phone",
    icon("lock", 23),
    box(
      "iv-detail",
      heading("Encrypted phone transfer"),
      make(
        "span",
        "iv-muted",
        "Open a .aetherhealth file with its separate key. If you need to leave the phone app to move the file, enter the key first.",
      ),
    ),
    file,
    box("iv-phone-actions", keyFirst, choose),
  );
}
