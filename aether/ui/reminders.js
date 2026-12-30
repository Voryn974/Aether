// Reminders for calendar events. The desktop decides when one is due and may show
// a system notification. This page lists due reminders until someone answers them.
import {
  box,
  btn,
  closeModal,
  commitButton,
  field,
  heading,
  hint,
  input,
  make,
  modal,
  para,
  problem,
  row,
  select,
  spacer,
  stack,
  toast,
  tool,
} from "./kit.js";
import { icon } from "./icons.js";
import { clock, dueAt, pretty, today, wallClock } from "./dates.js";

const leads = [
  [0, "At the start time"],
  [5, "5 minutes before"],
  [10, "10 minutes before"],
  [15, "15 minutes before"],
  [30, "30 minutes before"],
  [60, "1 hour before"],
  [120, "2 hours before"],
  [1440, "1 day before"],
];
export function leadText(lead) {
  const [, label] = leads.find(([minutes]) => minutes === lead) || leads[0];
  return label[0].toLowerCase() + label.slice(1);
}

export function reminderInput(initial, saved = {}) {
  const choice = select(
    [["", "No reminder"], ...leads.map(([minutes, label]) => [String(minutes), label])],
    String(initial ?? ""),
  );
  choice.dataset.reminder = "yes";
  return {
    panel: field("Reminder", choice),
    // Return one lead time per entry, or stop with an explanation.
    leads(entries) {
      if (choice.value === "") return entries.map(() => null);
      const lead = Number(choice.value);
      if (entries.some((entry) => !entry.time))
        throw Error("Add a start time for the reminder, or choose No reminder.");
      const [first] = entries;
      const unchanged =
        first.id && lead === initial && first.day === saved.day && first.time === saved.time;
      if (
        !unchanged &&
        entries.every((entry) => !entry.done && dueAt(entry, lead) <= wallClock())
      )
        throw Error("That reminder time has passed. Choose a later time or No reminder.");
      return entries.map(() => lead);
    },
  };
}

const when = (day, time) => (day === today() ? "" : pretty(day) + " · ") + clock(time);
function dueLabel(item) {
  const [day, time] = item.at.split("T");
  const event = when(item.day, item.time);
  // Allow for the desktop's few seconds between checks before calling it late.
  const late = Date.parse(wallClock() + "Z") - Date.parse(item.at + "Z") > 120000;
  if (!late) return event;
  return item.at === item.day + "T" + item.time
    ? "Was due " + event
    : event + " · Reminder was due " + when(day, time);
}

export async function manageReminders(ctx) {
  const [{ titles, upcoming, total }, { available }] = await Promise.all([
    ctx.api("planner-reminders"),
    ctx.api("reminder-desktop", { action: "status" }),
  ]);
  if (!ctx.canOpen()) return;
  const show = Object.assign(input("", "", "checkbox"), { checked: titles, id: "reminder-titles" });
  show.onchange = async () => {
    show.disabled = true;
    try {
      await ctx.api("planner-reminder-titles", { show: show.checked });
    } catch (error) {
      show.checked = !show.checked;
      problem(error);
    } finally {
      show.disabled = false;
    }
  };
  const list = stack(heading("Coming up"));
  for (const item of upcoming) {
    const [day, time] = item.at.split("T");
    list.append(
      box(
        "agenda-line",
        icon("bell", 16),
        box("grow", make("strong", "", item.name), hint("Alerts " + pretty(day) + " · " + clock(time))),
      ),
    );
  }
  if (!total) list.append(hint("No reminders set. Choose a reminder when you add or edit an event."));
  else if (total > upcoming.length) list.append(hint("And " + (total - upcoming.length) + " more."));
  const test = commitButton(
    "Send a test notification",
    "bell",
    async () => {
      const result = await ctx.api("reminder-desktop", { action: "test" });
      toast(
        result.available
          ? "Test sent. If nothing appeared, check your system’s notification settings."
          : "This desktop does not offer notifications to Aether.",
      );
    },
    "secondary",
  );
  test.id = "reminder-test";
  modal(
    "Reminders",
    stack(
      list,
      make("hr"),
      make(
        "label",
        "row",
        show,
        box(
          "grow",
          "Show event titles in desktop notifications",
          hint(
            "Off by default. Your system can show notifications on its lock screen and keep a history of them.",
          ),
        ),
      ),
      available
        ? test
        : hint(
            "This desktop does not offer notifications to Aether. Reminders still appear in this window.",
          ),
      make("hr"),
      heading("What reminders cannot do"),
      para(
        "Aether must be running. Reminders do not alert while Aether is closed or the computer is asleep. Missed ones from the last 7 days are listed when you return.",
      ),
      hint(
        "While a protected profile is locked, you are told only that a reminder is due. After Aether restarts, that profile’s reminders wait until you unlock it. Do not rely on reminders for medication or emergencies.",
      ),
    ),
    [spacer(), btn("Done", null, closeModal, "primary")],
  );
}

const shown = 3;
export function initReminders({ api, go }) {
  const alert = make("div", "reminder-title");
  alert.setAttribute("role", "alert");
  const list = box("reminder-list");
  const panel = make("section", "", alert, list);
  panel.id = "reminder-alerts";
  panel.setAttribute("aria-label", "Due reminders");
  // A manual popover stays visible above an open dialog without closing it.
  panel.popover = "manual";
  document.body.append(panel);
  let due = [],
    warning = null,
    ticket = 0,
    before = null;
  panel.addEventListener("focusin", (event) => {
    if (event.relatedTarget && !panel.contains(event.relatedTarget)) before = event.relatedTarget;
  });

  function draw() {
    const focused = panel.contains(document.activeElement);
    const text = warning
      ? warning.title
      : due.length === 1
        ? "Reminder: " + due[0].name
        : due.length + " reminders are due";
    // Announce only a change, not every redraw.
    if (alert.textContent !== text) alert.textContent = text;
    list.replaceChildren();
    if (warning)
      list.append(
        row(
          box("grow", hint(warning.message)),
          tool("Close this message", "close", () => {
            warning = null;
            draw();
          }),
        ),
      );
    for (const item of due.slice(0, shown)) list.append(entry(item));
    if (due.length > 1)
      list.append(
        row(
          hint(due.length > shown ? "And " + (due.length - shown) + " more" : ""),
          spacer(),
          commitButton("Dismiss all", null, () => answer(due), "subtle"),
        ),
      );
    const open = due.length > 0 || !!warning;
    if (open && !panel.matches(":popover-open")) panel.showPopover();
    if (!open && panel.matches(":popover-open")) panel.hidePopover();
    if (!focused) return;
    if (open) list.querySelector("button")?.focus();
    else if (before?.isConnected) before.focus();
  }
  function show(result) {
    due = result.due;
    draw();
  }
  async function answer(items, snooze = false) {
    ticket++;
    const rows = items.map(({ id, at }) => ({ id, at }));
    show(await api("planner-reminder-answer", { items: rows, snooze }));
  }
  function entry(item) {
    const action = (label, glyph, handler, name) => {
      const button = commitButton(label, glyph, handler, "subtle");
      button.setAttribute("aria-label", name + ": " + item.name);
      return button;
    };
    return box(
      "reminder-item",
      // A single reminder is already named in the title above.
      due.length > 1 ? make("strong", "", item.name) : null,
      hint(dueLabel(item)),
      box(
        "row wrap",
        action("Dismiss", "check", () => answer([item]), "Dismiss"),
        action("Snooze 10 min", "clock", () => answer([item], true), "Snooze 10 minutes"),
        action("Open day", "calendar", () => go("calendar", item.day), "Open day"),
      ),
    );
  }
  async function refresh() {
    const current = ++ticket;
    try {
      const result = await api("planner-reminders");
      if (current === ticket) show(result);
    } catch (error) {
      if (current !== ticket) return;
      warn("Reminders unavailable", error.message);
    }
  }
  function warn(title, message) {
    warning = { title, message };
    draw();
  }
  window.addEventListener("aether-reminders", refresh);
  void refresh();
  return { refresh, warn };
}
