import {
  make,
  box,
  row,
  stack,
  hint,
  heading,
  spacer,
  btn,
  tool,
  field,
  input,
  select,
  section,
  modal,
  closeModal,
  confirmAction,
  commitButton,
  editArea,
  requireValid,
  para,
} from "./kit.js";
import {
  today,
  pretty,
  monday,
  shift,
  nextMonth,
  validDay,
  clock,
  capitalize,
  waterSummary,
} from "./dates.js";
import { closeAfterSave, guardWorkoutCheck } from "./planner.js";
import { conflictGroups } from "./daily-plan.js";
import { leadText, manageReminders, reminderInput } from "./reminders.js";
import { checkSchedule, conflictButton, toggleScheduled } from "./calendar-conflicts.js";

export const timeValid = (t) => typeof t === "string" && (!t || /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(t));
// “remind” is the saved or suggested lead time in minutes, or null for none.
export function eventInputs(item, remind = item.remind ?? null) {
  const name = Object.assign(input("Event or task", item.name || ""), {
    required: true,
    maxLength: 180,
  });
  const day = Object.assign(input("", item.day, "date"), {
    min: "0100-01-01",
    max: "9998-12-31",
    required: true,
  });
  const time = input("", item.time || "", "time"),
    end = input("", item.end || "", "time");
  const note = editArea(item.note || "", "Details or location", 2000, 2);
  const done = Object.assign(input("", "", "checkbox"), { checked: item.done === true });
  const reminder = reminderInput(remind, item);
  const panel = stack(
    field("Title", name),
    field("Date", day),
    box("pair", field("Start · optional", time), field("End · optional", end)),
    reminder.panel,
    field("Notes", note),
    make("label", "row", done, box("grow", "Completed")),
  );
  panel.classList.add("event-form");
  function record() {
    if (!requireValid(name, day, time, end)) throw Error("Complete the event details.");
    if (!name.value.trim() || !validDay(day.value)) throw Error("Give this event a name and a date.");
    if (end.value && (!time.value || time.value >= end.value))
      throw Error("Choose an end after the start on the same day.");
    return {
      kind: "event",
      name: name.value.trim(),
      day: day.value,
      time: time.value,
      end: end.value,
      note: note.value,
      done: done.checked,
    };
  }
  return { panel, record, name, leads: reminder.leads };
}
// Recurring events are saved as separate entries. Fill in the dates from the
// first one, which can still be edited in the same form.
export function repeatInputs(initial = 0) {
  const repeat = select(
    [
      ["0", "Once"],
      ["1", "Daily"],
      ["7", "Weekly"],
    ],
    String(initial),
  );
  const count = Object.assign(input("", { 1: "7", 7: "4" }[initial] || "2", "number"), {
    min: 2,
    max: 52,
    required: true,
  });
  const occurrences = field("Occurrences", count);
  const update = () => (occurrences.hidden = repeat.value === "0");
  repeat.onchange = update;
  update();
  return {
    nodes: [
      box("pair", field("Repeat", repeat), occurrences),
      hint("Recurring tasks become individual calendar entries that you can edit separately."),
    ],
    expand(record) {
      if (repeat.value === "0") return [record];
      if (!count.reportValidity()) return null;
      return Array.from({ length: count.valueAsNumber }, (_, i) => ({
        ...record,
        day: shift(record.day, i * Number(repeat.value)),
      }));
    },
  };
}
export function editEvent(ctx, item = {}, { originalTime, conflicts } = {}) {
  const data = eventInputs({ day: ctx.day, ...item }, item.remind ?? ctx.reminders?.[item.id]);
  if (originalTime)
    data.panel.prepend(hint("Originally " + originalTime + ". Review this later time before saving."));
  const repeat = repeatInputs();
  if (!item.id) data.panel.append(...repeat.nodes);
  const remove = item.id
    ? btn(
        "Delete",
        "trash",
        async () => {
          if (
            await confirmAction(
              "Delete event?",
              para("Delete “" + item.name + "” from " + pretty(item.day) + "?"),
              "Delete",
              "danger",
            )
          )
            await ctx.remove([item.id]);
        },
        "danger",
      )
    : null;
  const approved = checkSchedule(ctx, data.panel, conflicts && { item, conflicts });
  const save = commitButton(item.id ? "Save changes" : "Add to calendar", "check", async () => {
    const record = data.record();
    const entries = repeat.expand(record);
    if (!entries) return;
    if (item.id) entries[0].id = item.id;
    const leads = data.leads(entries);
    if (!(await approved(entries))) return;
    const result = await ctx.save(entries, undefined, leads);
    if (!(await closeAfterSave(ctx, save, record.day))) return;
    if (!item.id)
      ctx.undo(
        result,
        result.length === 1 ? "Added " + record.name : "Added " + result.length + " events",
      );
  });
  modal(conflicts ? "Reopen event" : item.id ? "Edit event" : "New event", data.panel, [
    remove,
    spacer(),
    btn("Cancel", null, closeModal),
    save,
  ]);
  data.name.onkeydown = (e) => {
    if (e.key === "Enter") save.click();
  };
  (data.panel.querySelector("#keep-overlaps") || data.name).focus();
}

function calendarDay(ctx, d) {
  const items = ctx.entries.filter((i) => i.day === d && i.kind !== "grocery");
  const events = items
    .filter((e) => ["event", "workout", "meal"].includes(e.kind))
    .sort((a, b) => (a.time || "").localeCompare(b.time || ""));
  const b = btn("", null, () => ctx.navigate(d), "cal-day");
  const overlaps = conflictGroups(events).length > 0;
  b.dataset.day = d;
  b.title = pretty(d) + " · " + items.length + " entries";
  if (overlaps) b.title += " · Overlapping events";
  b.setAttribute("aria-label", b.title);
  b.setAttribute("aria-pressed", String(ctx.day === d));
  b.classList.toggle("cal-outside", d.slice(0, 7) !== ctx.day.slice(0, 7));
  b.classList.toggle("cal-now", d === today());
  b.append(
    row(
      make("strong", "", pretty(d, { day: "numeric" })),
      overlaps
        ? make("span", "busy-mark", "!")
        : events.length > 2
          ? hint("+" + (events.length - 2))
          : null,
    ),
  );
  for (const e of events.slice(0, 2)) {
    const x = box("cal-chip", make("i", "agenda-dot dot-" + e.kind), make("span", "truncate", e.name));
    if (e.done) x.classList.add("done");
    b.append(x);
  }
  const other = [...new Set(items.filter((e) => !events.includes(e)).map((e) => e.kind))];
  const dots = box(
    "date-dots",
    ...[...new Set(items.map((e) => e.kind))].map((k) => make("i", "dot-" + k)),
  );
  if (other.length)
    b.append(box("cal-other", ...other.slice(0, 5).map((k) => make("i", "agenda-dot dot-" + k))));
  b.append(dots);
  return b;
}
function scheduleRow(ctx, item) {
  const toggle = commitButton(
    "",
    item.done ? "check" : null,
    () => toggleScheduled(ctx, item),
    "round-check" + (item.done ? " checked" : ""),
  );
  guardWorkoutCheck(toggle, item);
  toggle.setAttribute("role", "checkbox");
  toggle.setAttribute("aria-checked", String(item.done));
  toggle.setAttribute("aria-label", "Complete " + item.name);
  const time =
    item.kind === "workout"
      ? "Workout" + (item.minutes ? " · " + item.minutes + " min" : "")
      : clock(item.time) + (item.end ? " – " + clock(item.end) : "");
  const lead = ctx.reminders?.[item.id];
  const edit = () => (item.kind === "workout" ? workout(ctx, item) : editEvent(ctx, item));
  const linked = ctx.linked(
    item.kind === "workout" ? "Workout" : "Calendar item",
    () => [item.name, item.day + " · " + time, item.note].filter(Boolean).join("\n"),
    { compact: true },
  );
  return box(
    "agenda-line",
    toggle,
    box(
      "grow",
      make("strong", item.done ? "done" : "", item.name),
      hint(time),
      lead === undefined || item.done ? null : hint("Reminder " + leadText(lead)),
      item.note ? hint(item.note) : null,
    ),
    row(linked, tool("Edit " + item.name, "edit", edit)),
  );
}
async function workout(ctx, item) {
  const { editWorkout } = await import("./workouts.js");
  if (ctx.canOpen()) editWorkout(ctx, item);
}
async function openLog(ctx, dest) {
  if (dest === "insights") {
    const { showRecovery } = await import("./insights.js");
    if (!ctx.canOpen()) return;
    showRecovery();
  }
  await ctx.go(dest, ctx.day);
}
function agenda(ctx) {
  const { day, entries } = ctx,
    list = entries.filter((e) => e.day === day);
  const panel = box(
    "card stack agenda",
    row(
      heading(pretty(day)),
      btn("Open day", "right", () => ctx.go("today", day), "subtle"),
    ),
  );
  const events = list
    .filter((e) => e.kind === "event" || e.kind === "workout")
    .sort((a, b) => (a.time || "").localeCompare(b.time || ""));
  if (!events.length) panel.append(hint("No events or workouts scheduled."));
  const review = conflictButton(ctx, events, (event, originalTime) =>
    editEvent(ctx, event, { originalTime }),
  );
  if (review) panel.append(review);
  for (const e of events) panel.append(scheduleRow(ctx, e));
  panel.append(
    box(
      "row wrap",
      btn("Add event", "plus", () => editEvent(ctx)),
      btn("Workout", "barbell", () => workout(ctx), "subtle"),
    ),
  );
  const meals = list.filter((e) => e.kind === "meal");
  if (meals.length) {
    panel.append(make("hr"), heading("Planned meals"));
    for (const m of meals) {
      const recorded = ctx.logged.has("Planned meal " + m.id);
      const log = commitButton(
        recorded ? "Logged" : "Log",
        recorded ? "check" : "plus",
        async () => {
          const { logFromCalendar } = await import("./meals.js");
          if (ctx.canOpen()) logFromCalendar(ctx, m);
        },
        "subtle",
      );
      log.setAttribute("aria-label", (recorded ? "Update log for " : "Log ") + m.name);
      panel.append(
        box(
          "row meal-calendar-entry",
          btn(
            capitalize(m.slot) + " · " + m.name,
            "bowl",
            () => ctx.go("meals", day),
            "agenda-link grow",
          ),
          log,
        ),
      );
    }
  }
  const sum = (kind, key) => list.reduce((n, v) => n + (v.kind === kind ? v[key] : 0), 0);
  const { logged } = waterSummary(
    list.filter((e) => e.kind === "water"),
    ctx.goals,
  );
  const related = [
    [
      "food",
      "utensils",
      sum("food", "kcal") +
        " kcal · " +
        logged +
        (ctx.goals.unit === "oz" ? " fl oz" : " ml") +
        " water",
      list.some((e) => ["food", "water"].includes(e.kind)),
    ],
    [
      "habits",
      "habit",
      list.filter((e) => e.kind === "check").length + " habit checks",
      list.some((e) => e.kind === "check"),
    ],
    ["journal", "book", "Open daily notes", list.some((e) => e.kind === "journal")],
    ["insights", "chart", "Recovery recorded", list.some((e) => e.kind === "recovery")],
    ["focus", "focus", sum("focus", "minutes") + " min of focus", sum("focus", "minutes") > 0],
  ].filter((r) => r[3]);
  if (related.length)
    panel.append(
      make("hr"),
      heading("Daily log"),
      ...related.map(([dest, glyph, label]) =>
        btn(label, glyph, () => openLog(ctx, dest), "agenda-link"),
      ),
    );
  return panel;
}

export function renderCalendar(ctx) {
  const { day } = ctx;
  const month = pretty(day, { month: "long", year: "numeric" });
  const jump = Object.assign(input("", day, "date"), { min: "0100-01-01", max: "9998-12-31" });
  jump.setAttribute("aria-label", "Jump to date");
  jump.onchange = () => {
    if (validDay(jump.value)) ctx.navigate(jump.value);
  };
  const grid = box(
    "month-grid",
    ...["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => make("strong", "weekday", d)),
  );
  const first = day.slice(0, 8) + "01";
  const start = monday(first);
  const length = shift(start, 35) < nextMonth(first, 1) ? 42 : 35;
  for (let i = 0; i < length; i++) grid.append(calendarDay(ctx, shift(start, i)));
  const calendar = box(
    "card stack calendar-panel",
    box(
      "row wrap",
      box(
        "row",
        tool("Previous month", "left", () => ctx.navigate(nextMonth(day, -1))),
        heading(month),
        tool("Next month", "right", () => ctx.navigate(nextMonth(day, 1))),
      ),
      box(
        "row",
        jump,
        btn("Today", null, () => ctx.navigate(today()), "secondary"),
      ),
    ),
    grid,
    box(
      "calendar-key",
      ...["Event", "Workout", "Meal", "Water", "Other"].map((k, i) =>
        box("row", make("i", "agenda-dot dot-" + (i === 4 ? "check" : k.toLowerCase())), hint(k)),
      ),
    ),
  );
  const from = monday(day);
  const work = ctx.entries.filter(
    (e) => e.kind === "workout" && e.day >= from && e.day <= shift(from, 6),
  );
  const planned = work.reduce((n, w) => n + w.minutes, 0);
  const completed = work.reduce((n, w) => n + (w.done ? w.minutes : 0), 0);
  const meter = Object.assign(make("progress"), { max: Math.max(1, planned), value: completed });
  meter.setAttribute("aria-label", "Completed training minutes");
  const block = box(
    "card stack",
    heading("Training week"),
    hint(pretty(from) + " – " + pretty(shift(from, 6))),
    meter,
    hint(completed + " of " + planned + " min completed"),
    btn("View workouts", "barbell", () => ctx.go("workouts", day), "subtle"),
  );
  const plan = btn("Plan with AI", "sparkle", async () => {
    const { quickAI } = await import("./quick.js");
    if (ctx.canOpen()) quickAI(ctx, "", "events");
  });
  ctx.root.replaceChildren(
    box(
      "page stack",
      section(
        "Calendar",
        "Plan your time and see each day’s activity.",
        box(
          "row wrap",
          btn("Reminders", "bell", () => manageReminders(ctx)),
          plan,
          btn("New event", "plus", () => editEvent(ctx), "primary"),
        ),
      ),
      box("calendar-layout", calendar, stack(agenda(ctx), block)),
    ),
  );
}
