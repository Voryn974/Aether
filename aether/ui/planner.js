// The full edition shares one selected civil day across its planner views.
import {
  $,
  make,
  box,
  row,
  stack,
  hint,
  heading,
  chip,
  spacer,
  btn,
  tool,
  field,
  input,
  section,
  toast,
  problem,
  modal,
  closeModal,
  confirmAction,
  commitButton,
  numberField,
  requireValid,
  para,
} from "./kit.js";
import { iso, today, pretty, clock, validDay, shift, monday, waterSummary, toMl } from "./dates.js";
import { icon } from "./icons.js";
import { briefing, customize, dashboard } from "./daily-board.js";
import { initReminders } from "./reminders.js";
import { toggleScheduled } from "./calendar-conflicts.js";

const totals = (items, key) => items.reduce((n, item) => n + item[key], 0);
const daily = (ctx, kind, day = ctx.day) => ctx.entries.filter((i) => i.day === day && i.kind === kind);
const dayString = (day) => pretty(day, { weekday: "long", month: "long", day: "numeric" });
const arrow = (text, action) => btn(text, "right", action, "block-title");
const pad = (n) => String(n).padStart(2, "0");
function greeting(day) {
  if (day !== today()) return pretty(day, { weekday: "long" }) + "’s plan";
  const h = new Date().getHours();
  return "Good " + (h < 12 ? "morning" : h < 18 ? "afternoon" : "evening");
}

// A save already refreshed the selected day. Keep the editor open through
// any remaining date change so a second draft cannot start on a stale view.
export async function closeAfterSave(ctx, button, targetDay) {
  if (!button.closest("dialog[open]")) return false;
  if (targetDay !== ctx.day) {
    await ctx.navigate(targetDay);
    if (!button.closest("dialog[open]")) return false;
  }
  closeModal();
  return true;
}

export function dateStepper(ctx) {
  const picker = input("", ctx.day, "date");
  Object.assign(picker, { min: "0100-01-01", max: "9998-12-31" });
  picker.setAttribute("aria-label", "Selected day");
  picker.onchange = () => {
    if (validDay(picker.value)) ctx.navigate(picker.value);
  };
  return box(
    "day-stepper",
    tool("Previous day", "left", () => ctx.navigate(shift(ctx.day, -1))),
    picker,
    tool("Next day", "right", () => ctx.navigate(shift(ctx.day, 1))),
    ctx.day !== today() ? btn("Today", null, () => ctx.navigate(today()), "subtle") : null,
  );
}

function smallAction(label, handler) {
  const button = btn(label, "plus", handler, "tiny-add");
  button.title = label;
  return button;
}
function checkAction(name, done, action) {
  const b = commitButton("", done ? "check" : null, action, "round-check" + (done ? " checked" : ""));
  b.setAttribute("role", "checkbox");
  b.setAttribute("aria-label", name);
  b.setAttribute("aria-checked", String(done));
  return b;
}
export function guardWorkoutCheck(button, item) {
  if (item.kind === "workout" && !item.done && item.day > today()) {
    button.disabled = true;
    button.title = "You can complete a workout on or after its scheduled date.";
  }
  return button;
}
function todaySchedule(ctx) {
  const events = [...daily(ctx, "event"), ...daily(ctx, "workout")].sort(
    (a, b) => Number(a.done) - Number(b.done) || (a.time || "").localeCompare(b.time || ""),
  );
  const total = events.length;
  const panel = box(
    "day-block schedule-block",
    row(
      arrow("Schedule", () => ctx.go("calendar", ctx.day)),
      hint(events.filter((x) => x.done).length + " of " + total),
    ),
  );
  if (!total)
    panel.append(box("free-day", icon("calendar", 23), make("span", "", "Your schedule is clear")));
  for (const e of events.slice(0, 3)) {
    const open = btn(
      "",
      null,
      async () => {
        const edit =
          e.kind === "event"
            ? (await import("./calendar.js")).editEvent
            : (await import("./workouts.js")).editWorkout;
        if (ctx.canOpen()) edit(ctx, e);
      },
      "entry-title",
    );
    open.append(
      make("span", "truncate", e.name),
      e.kind === "event" ? hint(clock(e.time)) : icon("barbell", 15),
    );
    open.title = e.name;
    const check = checkAction(e.name, e.done, () => toggleScheduled(ctx, e));
    panel.append(box("entry-row" + (e.done ? " complete" : ""), guardWorkoutCheck(check, e), open));
  }
  if (total > 3)
    panel.append(
      btn("View " + (total - 3) + " more", null, () => ctx.go("calendar", ctx.day), "inline-more"),
    );
  else
    panel.append(
      smallAction("Add event", async () => {
        const { editEvent } = await import("./calendar.js");
        if (ctx.canOpen()) editEvent(ctx);
      }),
    );
  return panel;
}
export function waterGlass(fraction) {
  const vessel = box("water-glass", box("water-liquid"), box("water-rim"), box("water-glint"));
  vessel.style.setProperty("--level", Math.min(100, Math.max(0, fraction * 100)) + "%");
  vessel.setAttribute("aria-hidden", "true");
  return box("vessel", vessel);
}
function todayWater(ctx) {
  const { unit } = ctx.goals;
  const { logged, goal, ratio } = waterSummary(daily(ctx, "water"), ctx.goals);
  const future = ctx.day > today();
  const sizes = unit === "ml" ? [200, 350, 500] : [8, 16, 24];
  const add = box("sip-row");
  for (const n of sizes) {
    const b = commitButton(
      "+" + n,
      null,
      async () => {
        const records = await ctx.save([{ kind: "water", day: ctx.day, ml: toMl(n, unit) }]);
        ctx.undo(records, n + (unit === "oz" ? " fl oz" : " ml") + " of water added");
      },
      "sip",
    );
    b.disabled = future;
    b.title = "Add " + n + (unit === "oz" ? " fl oz" : " ml") + " of water";
    b.setAttribute("aria-label", b.title);
    add.append(b);
  }
  return box(
    "day-block water-block",
    waterGlass(ratio),
    box(
      "water-info",
      arrow("Water", () => ctx.go("food", ctx.day)),
      box(
        "big-stat",
        String(logged),
        make("small", "", "/ " + goal + (unit === "oz" ? " fl oz" : " ml")),
      ),
      hint(
        future
          ? "Logging opens on this day"
          : ratio >= 1
            ? "Target reached"
            : Math.floor(100 * ratio) + "% of goal",
      ),
      add,
      future
        ? btn("Go to today", null, () => ctx.navigate(today()), "inline-more")
        : btn(
            "Custom",
            null,
            async () => {
              const { waterEditor } = await import("./food.js");
              if (ctx.canOpen()) waterEditor(ctx);
            },
            "inline-more",
          ),
    ),
  );
}
function todayFood(ctx) {
  const items = daily(ctx, "food"),
    kcal = totals(items, "kcal");
  const goal = ctx.goals.kcal;
  const ring = box("day-donut", icon("utensils", 18));
  ring.style.setProperty("--pct", Math.min(100, goal ? (100 * kcal) / goal : 0) + "%");
  const log = smallAction("Log food", async () => {
    const { foodEditor } = await import("./food.js");
    if (ctx.canOpen()) foodEditor(ctx);
  });
  const plan = btn("Meal plan", null, () => ctx.go("meals", ctx.day), "inline-more");
  return box(
    "day-block energy-block",
    row(
      arrow("Nutrition", () => ctx.go("food", ctx.day)),
      ring,
    ),
    box("big-stat", kcal.toLocaleString(), make("small", "", "kcal")),
    hint(
      goal
        ? goal.toLocaleString() + " kcal target"
        : Math.round(totals(items, "protein")) + " g protein",
    ),
    box("row wrap", log, plan),
  );
}
function habitsFor(ctx) {
  return ctx.entries.filter((i) => i.kind === "habit" && i.start <= ctx.day);
}
function editHabit(ctx, habit) {
  const name = input("Read for 15 minutes", habit?.name);
  name.maxLength = 180;
  name.required = true;
  const start = input("", habit?.start || ctx.day, "date");
  start.required = true;
  const save = commitButton(habit ? "Save changes" : "Add habit", "check", async () => {
    if (!requireValid(name, start)) return;
    if (!validDay(start.value)) return toast("Choose a valid date.");
    await ctx.save([{ ...habit, kind: "habit", name: name.value, start: start.value }]);
    if (save.isConnected) closeModal();
  });
  const remove = habit
    ? btn(
        "Delete",
        "trash",
        async () => {
          if (
            await confirmAction(
              "Delete habit?",
              para("This also removes all recorded days for " + habit.name + "."),
              "Delete",
              "danger",
            )
          )
            await ctx.remove([habit.id]);
        },
        "danger",
      )
    : null;
  modal(
    habit ? "Edit habit" : "New habit",
    stack(
      field("Habit", name),
      field("Start date", start),
      hint("Track this daily. Your streak counts consecutive completed days."),
    ),
    [remove, spacer(), btn("Cancel", null, closeModal), save],
  );
  name.onkeydown = (e) => {
    if (e.key === "Enter") save.click();
  };
  name.focus();
}
function habitToggle(ctx, h, day) {
  const check = ctx.entries.find((i) => i.kind === "check" && i.habit === h.id && i.day === day);
  const b = checkAction(h.name + " · " + pretty(day), !!check, () =>
    check ? ctx.remove([check.id]) : ctx.save([{ kind: "check", day, habit: h.id }]),
  );
  b.title = h.name + " · " + pretty(day);
  b.disabled = day < h.start || day > today();
  return b;
}
function todayHabits(ctx) {
  const habits = habitsFor(ctx);
  const panel = box(
    "day-block habit-block",
    row(
      arrow("Habits", () => ctx.go("habits", ctx.day)),
      hint(daily(ctx, "check").length + " of " + habits.length),
    ),
  );
  if (!habits.length)
    panel.append(box("free-day", icon("habit", 24), make("span", "", "Start a daily routine")));
  for (const h of habits.slice(0, 3)) {
    const open = btn("", null, () => editHabit(ctx, h), "entry-title");
    open.append(make("span", "truncate", h.name), hint((ctx.streaks[h.id] || 0) + "d"));
    panel.append(box("entry-row", habitToggle(ctx, h, ctx.day), open));
  }
  panel.append(
    habits.length > 3
      ? btn("All habits", null, () => ctx.go("habits", ctx.day), "inline-more")
      : smallAction("New habit", () => editHabit(ctx)),
  );
  return panel;
}
function habitsView(ctx) {
  const from = monday(ctx.day),
    habits = ctx.entries.filter((i) => i.kind === "habit");
  const days = Array.from({ length: 7 }, (_, n) => shift(from, n));
  const grid = box(
    "card habit-grid",
    make("strong", "", "Daily habits"),
    ...days.map((d) =>
      btn(
        pretty(d, { weekday: "short" }) + " " + pretty(d, { day: "numeric" }),
        null,
        () => ctx.navigate(d),
        d === ctx.day ? "date-on" : "",
      ),
    ),
    make("span", "", "Streak"),
  );
  for (const h of habits) {
    grid.append(
      btn(h.name, "edit", () => editHabit(ctx, h), "habit-edit"),
      ...days.map((d) => habitToggle(ctx, h, d)),
      chip((ctx.streaks[h.id] || 0) + " days", "good"),
    );
  }
  const main = box(
    "page stack",
    section(
      "Habits",
      "Track daily routines and see your streaks as of " + pretty(ctx.day) + ".",
      btn("New habit", "plus", () => editHabit(ctx), "primary"),
    ),
    dateStepper(ctx),
  );
  if (habits.length) main.append(box("horizontal", grid));
  else
    main.append(
      box(
        "card empty",
        icon("habit", 40),
        heading("Add a daily habit"),
        para("Choose one small routine to repeat, such as stretching or reading."),
        btn("Create a habit", "plus", () => editHabit(ctx)),
      ),
    );
  ctx.root.replaceChildren(main);
}

// The desktop keeps a copy of the timer's numbers so it can outlast a profile
// lock, which reloads this page. Nothing else about the session is kept.
function focusController(onComplete, api) {
  let current = null,
    changed = false,
    saving = Promise.resolve();
  function keep() {
    changed = true;
    const timer = current && {
      minutes: current.minutes,
      ...(current.until ? { until: current.until } : { left: current.left }),
    };
    // Send changes in order. Losing one only affects a timer that meets a lock.
    saving = saving.then(() => api("focus-timer", { timer })).catch(() => {});
  }
  function left() {
    return current?.until ? Math.max(0, current.until - Date.now()) : current?.left || 0;
  }
  function value() {
    const secs = Math.ceil(left() / 1000);
    return pad(Math.floor(secs / 60)) + ":" + pad(secs % 60);
  }
  function tick() {
    if (!current) return;
    if (current.until && !left()) {
      const { minutes, until } = current;
      current = null;
      // The desktop logs and forgets the timer in one step, so a lock at this
      // moment cannot record it twice.
      const log = { minutes, day: iso(new Date(until)) };
      const logged = saving.then(() => api("focus-timer", { log }));
      saving = logged.catch(() => {});
      onComplete(minutes, logged);
      return;
    }
    for (const display of document.querySelectorAll(".live-timer")) display.textContent = value();
  }
  setInterval(tick, 500);
  return {
    get active() {
      return !!current;
    },
    async restore() {
      const { timer } = await api("focus-timer", {});
      // A timer started or cleared in the meantime takes priority.
      if (!timer || changed) return false;
      current = timer;
      return true;
    },
    start(minutes, ctx) {
      if (current) return;
      current = { minutes, until: Date.now() + minutes * 60000 };
      keep();
      ctx.redraw();
    },
    cancel() {
      current = null;
      keep();
    },
    controls(ctx, compact = false) {
      if (current) {
        const pause = tool(current.until ? "Pause" : "Resume", current.until ? "pause" : "play", () => {
          if (current.until) {
            current.left = left();
            current.until = null;
          } else current.until = Date.now() + current.left;
          keep();
          ctx.redraw();
        });
        return box(
          "timer-panel",
          make("strong", "live-timer", value()),
          row(
            pause,
            tool("Cancel timer", "stop", () => {
              this.cancel();
              ctx.redraw();
            }),
          ),
        );
      }
      const picks = box(compact ? "focus-picks" : "row wrap");
      for (const n of [25, 50, 90]) {
        const b = btn(
          n + " min",
          "play",
          () => this.start(n, ctx),
          compact ? "focus-start" : "secondary",
        );
        b.title = "Start " + n + " minutes now";
        picks.append(b);
      }
      return picks;
    },
  };
}
function todayFocus(ctx) {
  const mins = totals(daily(ctx, "focus"), "minutes");
  return box(
    "day-block focus-block",
    row(
      arrow("Focus", () => ctx.go("focus", ctx.day)),
      hint(mins + " min"),
    ),
    ctx.timer.controls(ctx, true),
  );
}
function focusView(ctx) {
  const custom = numberField(30, 1, 1440);
  const timer = ctx.timer;
  const list = box("card stack", row(heading("Completed sessions"), dateStepper(ctx)));
  const items = daily(ctx, "focus");
  if (!items.length) list.append(hint("No sessions recorded on this day."));
  for (const item of items)
    list.append(
      row(
        box("grow", item.minutes + " minutes"),
        tool("Delete session", "trash", async () => {
          if (
            await confirmAction(
              "Delete session?",
              para("Remove " + item.minutes + " minutes from " + pretty(ctx.day) + "?"),
              "Delete",
              "danger",
            )
          )
            await ctx.remove([item.id]);
        }),
      ),
    );
  const session = box(
    "card stack",
    heading("Focus timer"),
    para("Keep Aether open. Finished timers are logged on the day they end."),
    timer.controls(ctx),
  );
  if (!timer.active)
    session.append(
      row(
        box("grow", field("Custom minutes", custom)),
        btn(
          "Start",
          "play",
          () => {
            if (custom.reportValidity()) timer.start(custom.valueAsNumber, ctx);
          },
          "primary",
        ),
      ),
    );
  ctx.root.replaceChildren(
    box(
      "page stack",
      section(
        "Focus",
        "Set aside time for one thing at a time.",
        chip(totals(items, "minutes") + " min · " + pretty(ctx.day)),
      ),
      session,
      list,
    ),
  );
}
function dateRibbon(ctx) {
  const strip = box(
    "date-strip",
    tool("Previous week", "left", () => ctx.navigate(shift(ctx.day, -7))),
  );
  const days = box("ribbon-days");
  const start = monday(ctx.day);
  for (let i = 0; i < 14; i++) {
    const day = shift(start, i);
    const dots = box("date-dots");
    const kinds = [
      ...new Set(ctx.entries.filter((x) => x.day === day && x.kind !== "grocery").map((x) => x.kind)),
    ];
    kinds.slice(0, 5).forEach((kind) => dots.append(make("i", "dot-" + kind)));
    const label = day === today() ? "Today" : pretty(day, { weekday: "short" });
    const b = btn(
      "",
      null,
      () => ctx.navigate(day),
      "ribbon-date" + (ctx.day === day ? " selected" : ""),
    );
    b.title = pretty(day);
    b.append(make("small", "", label), make("strong", "", pretty(day, { day: "numeric" })), dots);
    b.setAttribute("aria-label", day);
    b.setAttribute("aria-pressed", String(ctx.day === day));
    days.append(b);
  }
  strip.append(
    days,
    tool("Next week", "right", () => ctx.navigate(shift(ctx.day, 7))),
  );
  return strip;
}
function todayView(ctx, session) {
  const el = input("Add a task, food, or water…", session.draft);
  el.id = "day-entry";
  el.maxLength = 1000;
  el.setAttribute("aria-label", "Quick entry");
  el.oninput = () => (session.draft = el.value);
  // A water shortcut or a focus timer can update the dashboard while someone
  // types. Clear the entry only when the submitted text becomes a saved record.
  function forDraft(text) {
    return {
      ...ctx,
      undo(records, label) {
        if (session.draft.trim() === text) session.draft = "";
        ctx.undo(records, label);
      },
    };
  }
  const launch = commitButton("Add", "plus", async () => {
    const text = el.value.trim();
    if (!text) return el.focus();
    const isCurrent = () => el.isConnected && el.value.trim() === text && ctx.canOpen();
    const { quickAdd } = await import("./quick.js");
    if (isCurrent()) await quickAdd(forDraft(text), text, isCurrent);
  });
  launch.id = "day-submit";
  el.onkeydown = (e) => {
    if (e.key === "Enter" && !e.isComposing) launch.click();
  };
  const magic = tool("Plan with a local or cloud model", "sparkle", async () => {
    const { quickAI } = await import("./quick.js");
    const text = el.value.trim();
    if (el.isConnected && ctx.canOpen()) quickAI(forDraft(text), text);
  });
  magic.id = "day-ai";
  const date = btn(dayString(ctx.day), "calendar", () => ctx.go("calendar", ctx.day), "day-label");
  const mast = box(
    "today-mast",
    row(
      date,
      ctx.day === today() ? null : btn("Back to today", null, () => ctx.navigate(today()), "back-today"),
    ),
    make("h1", "", greeting(ctx.day)),
    box("day-compose", el, magic, launch),
  );
  const links = box(
    "quick-links",
    btn(
      "Log food",
      "utensils",
      async () => {
        const { foodEditor } = await import("./food.js");
        const text = el.value.trim();
        if (el.isConnected && ctx.canOpen()) foodEditor(forDraft(text), text);
      },
      "day-quick",
    ),
    btn(
      "Workout",
      "barbell",
      async () => {
        const { editWorkout } = await import("./workouts.js");
        if (ctx.canOpen()) editWorkout(ctx);
      },
      "day-quick",
    ),
    btn(
      "Ask Aether",
      "bubble",
      () => (el.value.trim() ? ctx.useDraft(el.value.trim()) : ctx.go("chat")),
      "day-quick",
    ),
    Object.assign(
      btn("Daily briefing", "sun", () => briefing(ctx), "day-quick"),
      { id: "day-brief" },
    ),
    Object.assign(
      btn("Customize", "sliders", () => customize(ctx), "day-quick"),
      { id: "day-customize" },
    ),
  );
  mast.append(links);
  if (session.undo) {
    const action = session.undo;
    mast.append(
      box(
        "undo-bar",
        icon("check", 16),
        make("span", "truncate", action.label),
        commitButton(
          "Undo",
          "undo",
          async () => {
            if (session.undo !== action) return;
            session.undo = null;
            await ctx.remove(action.ids);
          },
          "undo-action",
        ),
      ),
    );
  }
  const widgets = dashboard(ctx, {
    schedule: todaySchedule,
    water: todayWater,
    nutrition: todayFood,
    habits: todayHabits,
    focus: todayFocus,
  });
  ctx.root.replaceChildren(box("today-wrap", mast, spacer(), widgets, dateRibbon(ctx)));
}
function renderIfCurrent(ctx, render) {
  if (ctx.isCurrent()) return render(ctx);
}
const views = {
  today: todayView,
  habits: habitsView,
  focus: focusView,
  calendar: async (ctx) => renderIfCurrent(ctx, (await import("./calendar.js")).renderCalendar),
  meals: async (ctx) => renderIfCurrent(ctx, (await import("./meals.js")).renderMeals),
  workouts: async (ctx) => renderIfCurrent(ctx, (await import("./workouts.js")).renderWorkouts),
  food: async (ctx) => renderIfCurrent(ctx, (await import("./food.js")).renderFood),
  journal: async (ctx) => renderIfCurrent(ctx, (await import("./journal.js")).renderJournal),
  insights: async (ctx) => renderIfCurrent(ctx, (await import("./insights.js")).renderInsights),
};
export function initPlanner(services) {
  const { api, active } = services;
  let day = today(),
    version = 0,
    data = null,
    session = { draft: "", undo: null },
    lastDay = day;
  const timer = focusController(async (minutes, logged) => {
    try {
      await logged;
      session.undo = null;
      await load();
      toast("Focus complete · " + minutes + " minutes logged");
    } catch (e) {
      problem(e);
    }
  }, api);
  timer
    .restore()
    .then((restored) => restored && draw())
    .catch(() => {});
  const reminders = initReminders(services);
  // “remind” gives one lead time, or null, for each entry. Without it, saved reminders stay.
  async function save(entries, previous, remind) {
    const result = await api("planner-save", { entries, previous, remind });
    session.undo = null;
    if (result.reminderProblem)
      reminders.warn("Saved without a reminder", result.reminderProblem);
    await load();
    return result.entries;
  }
  async function remove(ids, previous) {
    await api("planner-delete", { ids, previous });
    session.undo = null;
    await load();
  }
  async function navigate(next) {
    if (!validDay(next)) return toast("Choose a valid day.");
    day = next;
    session.undo = null;
    await load();
  }
  function undo(records, label) {
    if (active() !== "today") return toast(label);
    session.undo = { label, ids: records.map((r) => r.id) };
    draw();
  }
  async function draw() {
    const name = active();
    if (!Object.hasOwn(views, name) || !data) return;
    const root = $(name);
    const renderedVersion = version;
    const isCurrent = () => renderedVersion === version && name === active();
    const canOpen = () => isCurrent() && !document.querySelector("dialog[open]");
    const ctx = {
      ...services,
      ...data,
      day,
      root,
      save,
      remove,
      navigate,
      undo,
      timer,
      load,
      redraw: draw,
      isCurrent,
      canOpen,
    };
    await views[name](ctx, session);
  }
  async function load() {
    const name = active(),
      ticket = ++version;
    if (!Object.hasOwn(views, name)) return;
    try {
      const mealLinks = name === "meals" || name === "calendar";
      // Two complete 30-day comparison windows, including the selected date.
      const lookback = name === "workouts" || name === "insights" ? 59 : 40;
      const result = await api("planner", {
        start: shift(day, -lookback),
        end: shift(day, 40),
        anchor: day,
        mealLinks,
      });
      if (ticket !== version || name !== active()) return;
      if (mealLinks)
        result.logged = new Map(
          [...result.entries, ...result.linkedFood]
            .filter((entry) => entry.kind === "food" && entry.source === "Meal plan")
            .map((entry) => [entry.note, entry]),
        );
      data = result;
      await draw();
    } catch (e) {
      if (ticket !== version || name !== active()) return;
      $(name).replaceChildren(
        box(
          "card stack",
          heading("Couldn’t open this view"),
          para(e.message),
          btn("Try again", "refresh", load),
        ),
      );
    }
  }
  function clearSession() {
    version++;
    session = { draft: "", undo: null };
    timer.cancel();
    data = null;
    day = today();
  }
  async function erase(protectedProfile) {
    if (
      !(await confirmAction(
        "Erase planner data?",
        stack(
          para(
            protectedProfile
              ? "Erase the planner in this protected profile only? The Standard workspace stays unchanged."
              : "Erase the planner in Standard only? Protected profiles stay unchanged.",
          ),
          para(
            "This removes calendar events and reminders, food and water logs, recipes, meal plans, meal preferences, pantry stock, grocery checks, workouts, recovery, journal, habits and focus history. Goals and the Today layout reset too.",
          ),
          hint("You cannot undo this. Backups, exported files, models and appearance stay in place."),
        ),
        "Erase planner",
        "danger",
      ))
    )
      return;
    if (active() !== "privacy") return;
    await api("planner-clear", { confirm: true });
    clearSession();
    // A planner page may have opened while the deletion was pending.
    await load();
    toast("Planner data erased.");
  }
  setInterval(() => {
    if (today() !== lastDay) {
      if (day === lastDay && active() === "today") navigate(today());
      lastDay = today();
    }
    const h = $("today").querySelector(".today-mast h1");
    if (h) h.textContent = greeting(day);
  }, 30000);
  return {
    eventTools() {
      return { day: today(), api, save, remove, navigate, undo, active };
    },
    async open(name, when) {
      if (validDay(when)) day = when;
      else if (name === "today") day = today();
      $(name).scrollTop = 0;
      await load();
    },
    clearSession,
    erase,
  };
}
