// Each activity is an independent calendar record. All summaries are calculated locally.
import { closeAfterSave } from "./planner.js";
import {
  make,
  box,
  row,
  stack,
  heading,
  hint,
  btn,
  tool,
  field,
  input,
  select,
  section,
  toast,
  modal,
  closeModal,
  confirmAction,
  commitButton,
  numberField,
  editArea,
  requireValid,
} from "./kit.js";
import { icon } from "./icons.js";
import { listFromModel, modelForm, plain } from "./planner-ai.js";
import { today, shift, monday, pretty, validDay, capitalize } from "./dates.js";
import { progressionAction, progressComparison } from "./progression.js";

const types = ["strength", "cardio", "mobility", "sport", "other"];
const muscles = [
  "chest",
  "back",
  "shoulders",
  "biceps",
  "triceps",
  "forearms",
  "core",
  "quads",
  "hamstrings",
  "glutes",
  "calves",
  "other",
];
const choices = (values) => values.map((value) => [value, capitalize(value)]);
const factors = { kg: 1, lb: 0.45359237, km: 1, mi: 1.609344 };
const convert = (value, from, to) => (value * factors[from]) / factors[to];
const decimals = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const fmt = (value) => decimals.format(value);
const sum = (items, value) => items.reduce((n, item) => n + value(item), 0);
const peak = (items, value) => items.reduce((n, item) => Math.max(n, value(item)), 0);
const fullDate = (day) => pretty(day, { month: "short", day: "numeric", year: "numeric" });
const dateLabel = (day) => pretty(day, { weekday: "long", month: "short", day: "numeric" });
const dateInput = (day) =>
  Object.assign(input("", day, "date"), { min: "0100-01-01", max: "9998-12-31", required: true });
const volume = (item) => item.weight * item.sets * item.reps;
// Treat an actual single as observed. Limit the Epley approximation to short sets.
function oneRep(item) {
  if (item.reps < 1 || item.reps > 10) return 0;
  return item.reps === 1 ? item.weight : item.weight * (1 + item.reps / 30);
}
function pace(minutes, distance, unit) {
  if (!(minutes > 0 && distance > 0)) return "—";
  const seconds = Math.round((60 * minutes) / distance);
  if (!Number.isSafeInteger(seconds)) return "—";
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0") + " / " + unit;
}

function tagged(control, name) {
  control.dataset.workout = name;
  return control;
}

function optionalNumber(value, max, key, step = 1) {
  const control = numberField(value || "", 0, max, step);
  control.required = false;
  control.placeholder = "0";
  return tagged(control, key);
}

function measurement(label, item, key, units) {
  const number = optionalNumber(item[key], 10000, key, "any");
  const unit = tagged(select(units, item[key + "Unit"]), key + "Unit");
  number.setAttribute("aria-label", label);
  unit.setAttribute("aria-label", label + " unit");
  let previous = unit.value;
  // Keep the unrounded base value until the user actually edits the number.
  let base;
  number.oninput = () => {
    base = undefined;
  };
  unit.onchange = () => {
    if (number.value) {
      base ??= number.valueAsNumber * factors[previous];
      number.value = Number((base / factors[unit.value]).toPrecision(10));
    }
    previous = unit.value;
  };
  const group = box("field", make("span", "", label), box("workout-measure", number, unit));
  return { number, unit, group };
}

function switcher(label, options, active, change) {
  const bar = box("tabs workout-tabs");
  bar.setAttribute("role", "group");
  bar.setAttribute("aria-label", label);
  const controls = new Map();
  function sync(value) {
    for (const [key, button] of controls) {
      button.setAttribute("aria-pressed", String(key === value));
      button.classList.toggle("chosen", key === value);
    }
  }
  for (const [key, text] of options) {
    const button = btn(
      text,
      null,
      () => {
        sync(key);
        change(key);
      },
      "",
    );
    button.dataset.choice = key;
    controls.set(key, button);
    bar.append(button);
  }
  sync(active);
  return bar;
}

export function editWorkout(ctx, item = {}) {
  const day = tagged(dateInput(item.day || ctx.day), "day");
  const name = tagged(input("e.g. Bench press", item.name ?? ""), "name");
  Object.assign(name, { required: true, maxLength: 180 });
  const category = tagged(select(choices(types), item.type || "strength"), "type");
  const muscle = tagged(select([["", "Unspecified"], ...choices(muscles)], item.muscle || ""), "muscle");
  const minutes = optionalNumber(item.minutes, 1440, "minutes");
  const sets = optionalNumber(item.sets, 1000, "sets");
  const reps = optionalNumber(item.reps, 10000, "reps");
  const weight = measurement("Weight", item, "weight", ["kg", "lb"]);
  const distance = measurement("Distance", item, "distance", ["km", "mi"]);
  const note = tagged(editArea(item.note || "", "Optional notes", 2000, 2), "note");
  let done = item.done ?? day.value <= today();
  let followDate = !item.id && item.done === undefined;
  const status = switcher(
    "Workout status",
    [
      ["planned", "Planned"],
      ["done", "Completed"],
    ],
    done ? "done" : "planned",
    (selected) => {
      followDate = false;
      done = selected === "done";
      sync();
    },
  );
  day.onchange = () => {
    if (!followDate || !validDay(day.value)) return;
    done = day.value <= today();
    for (const button of status.children) {
      const chosen = button.dataset.choice === (done ? "done" : "planned");
      button.classList.toggle("chosen", chosen);
      button.setAttribute("aria-pressed", String(chosen));
    }
  };
  const repeat = tagged(
    select(
      [
        ["1", "Once"],
        ["2", "Weekly × 2"],
        ["4", "Weekly × 4"],
        ["6", "Weekly × 6"],
      ],
      "1",
    ),
    "repeat",
  );
  repeat.setAttribute("aria-label", "Plan frequency");
  const preview = hint();
  preview.setAttribute("role", "status");
  const schedule = hint();
  const body = box(
    "stack workout-form",
    box("workout-form-head", status, repeat),
    schedule,
    box("workout-pair", field("Exercise or activity", name), field("Type", category)),
    box("workout-pair", field("Date", day), field("Duration (min)", minutes)),
    box("workout-three", field("Sets", sets), field("Reps per set", reps), weight.group),
    box("workout-pair", field("Primary muscle", muscle), distance.group),
    preview,
    field("Notes", note),
  );
  const count = () => (item.id || done ? 1 : Number(repeat.value));
  const value = (control) => control.valueAsNumber || 0;
  function sync() {
    const strength = category.value === "strength";
    muscle.disabled = !strength;
    repeat.hidden = !!item.id || done;
    const n = count();
    schedule.hidden = n === 1 || !validDay(day.value);
    if (!schedule.hidden) {
      const last = shift(day.value, (n - 1) * 7);
      schedule.textContent = validDay(last)
        ? n + " independent entries, one each week through " + fullDate(last) + "."
        : "Choose an earlier start date.";
    }
    saveLabel.textContent = item.id
      ? "Save changes"
      : done
        ? "Log workout"
        : n === 1
          ? "Plan workout"
          : "Plan " + n + " workouts";
    const record = { sets: value(sets), reps: value(reps), weight: value(weight.number) };
    const summary = [];
    if (strength && volume(record) > 0)
      summary.push(fmt(volume(record)) + " " + weight.unit.value + " volume");
    if (strength && oneRep(record) > 0)
      summary.push(
        fmt(oneRep(record)) +
          " " +
          weight.unit.value +
          " est. 1RM" +
          (record.reps > 1 ? " at near-maximal effort" : ""),
      );
    if (category.value === "cardio" && value(distance.number) > 0 && value(minutes) > 0) {
      summary.push(pace(value(minutes), value(distance.number), distance.unit.value) + " pace");
    }
    preview.textContent = summary.length
      ? summary.join("  ·  ")
      : "Metrics are optional. Switching units converts the entered amount.";
  }
  const save = commitButton(null, "check", async () => {
    if (!requireValid(name, day, minutes, sets, reps, weight.number, distance.number)) return;
    if (!name.value.trim()) {
      name.focus();
      return toast("Enter an exercise or activity.");
    }
    if (!validDay(day.value)) return toast("Choose a valid date.");
    if (done && day.value > today())
      return toast("Choose Planned for a future workout, or use today or an earlier date.");
    const entries = Array.from({ length: count() }, (_, index) => ({
      ...(item.id ? { id: item.id } : {}),
      kind: "workout",
      type: category.value,
      name: name.value.trim(),
      day: shift(day.value, index * 7),
      done,
      minutes: value(minutes),
      sets: value(sets),
      reps: value(reps),
      weight: value(weight.number),
      weightUnit: weight.unit.value,
      distance: value(distance.number),
      distanceUnit: distance.unit.value,
      muscle: category.value === "strength" ? muscle.value : "",
      note: note.value,
    }));
    if (entries.some((record) => !validDay(record.day))) return toast("Choose an earlier start date.");
    await ctx.save(entries);
    if (!(await closeAfterSave(ctx, save, entries[0].day))) return;
    toast(entries.length > 1 ? entries.length + " workouts planned." : "Workout saved.");
  });
  const saveLabel = make("span");
  save.append(saveLabel);
  body.oninput = sync;
  body.onchange = sync;
  sync();
  modal(
    item.id ? "Edit workout" : "Add workout",
    body,
    [btn("Cancel", null, closeModal), save],
    "wide workout-editor",
  );
  name.focus();
}

function weekPanel(ctx, all) {
  const start = monday(ctx.day);
  const week = Array.from({ length: 7 }, (_, i) => shift(start, i));
  const chosen = all.filter((item) => week.includes(item.day));
  const done = chosen.filter((item) => item.done);
  const total = sum(done, (item) => item.minutes);
  const active = new Set(done.map((item) => item.day)).size;
  const picker = dateInput(ctx.day);
  picker.setAttribute("aria-label", "Go to workout date");
  picker.onchange = () => {
    if (validDay(picker.value)) ctx.navigate(picker.value);
  };
  const jump = (delta, glyph, label) => {
    const day = shift(ctx.day, delta);
    const b = tool(label, glyph, () => ctx.navigate(day));
    b.disabled = !validDay(day);
    return b;
  };
  const from = pretty(start, {
    month: "short",
    day: "numeric",
    year: start.slice(0, 4) === week[6].slice(0, 4) ? undefined : "numeric",
  });
  const nav = box(
    "workout-nav",
    row(
      jump(-7, "left", "Previous week"),
      heading(from + " – " + fullDate(week[6])),
      jump(7, "right", "Next week"),
    ),
    row(
      btn("Today", null, () => ctx.navigate(today()), "subtle"),
      picker,
    ),
  );
  const summary = box(
    "workout-total",
    box("smalltitle", "Weekly activity"),
    box("workout-time", make("strong", "", fmt(total)), make("span", "", "min")),
    hint(active + " active day" + (active === 1 ? "" : "s") + " · " + done.length + " completed"),
    hint(chosen.length - done.length + " planned"),
  );
  const days = box("workout-days");
  for (const day of week) {
    const items = chosen.filter((item) => item.day === day);
    const completed = items.filter((item) => item.done).length;
    const button = btn(null, null, () => ctx.navigate(day), "workout-day");
    button.disabled = !validDay(day);
    button.dataset.day = day;
    if (day === today()) button.setAttribute("aria-current", "date");
    button.setAttribute("aria-pressed", String(day === ctx.day));
    const status = completed + " completed, " + (items.length - completed) + " planned";
    button.setAttribute("aria-label", fullDate(day) + ", " + status);
    button.title = status;
    const ring = box("workout-ring", make("span", "", String(Number(day.slice(-2)))));
    if (items.length) {
      ring.style.setProperty("--workout-pct", String((100 * completed) / items.length) + "%");
      ring.classList.add("workout-scheduled");
    }
    button.append(make("span", "", pretty(day, { weekday: "short" })), ring);
    days.append(button);
  }
  return box("card workout-week", nav, box("workout-overview", summary, days));
}

// Presets select a name and category only. They never record sample metrics.
const shortcuts = [
  [
    "Walk",
    "cardio",
    "M14 5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3ZM5 12l3-4 5-1 3 5 4 1M13 7l-3 7 5 3 1 5M10 14l-2 5-4 2",
  ],
  [
    "Run",
    "cardio",
    "M16 5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3ZM5 9l4-3 5 2 3 4 4-1M14 8l-5 6 6 2 2 5M9 14l-3 4-5-1",
  ],
  [
    "Cycle",
    "cardio",
    "M2 16a4 4 0 1 0 8 0 4 4 0 0 0-8 0Zm12 0a4 4 0 1 0 8 0 4 4 0 0 0-8 0ZM6 16l3-8h6l-3 8H6M12 16 8 6H6M18 16l-3-11h3",
  ],
  [
    "Squat",
    "strength",
    "M4 6h16M2 4v4m20-4v4M5 3v6m14-6v6M12 6l-4 8h8l-2 7h4M14 5a1.7 1.7 0 1 0-3.4 0 1.7 1.7 0 1 0 3.4 0Z",
  ],
  [
    "Bench press",
    "strength",
    "M2 16h18M4 16v5m14-5v5M8 12h9l5 5M10 12V5m-4 0h8M5 3v4m10-4v4M6 12a1.6 1.6 0 1 0-3.2 0 1.6 1.6 0 0 0 3.2 0Z",
  ],
  ["Stretch", "mobility", "M12 7a2 2 0 1 0 0-4 2 2 0 1 0 0 4ZM3 5l5 6h8l5-6M12 11v5M2 20l10-4 10 4"],
];
function quickPanel(ctx) {
  const grid = box("workout-quick");
  for (const [name, type, path] of shortcuts) {
    const image = icon("barbell", 23);
    image.querySelector("path").setAttribute("d", path);
    const b = btn(null, null, () => editWorkout(ctx, { name, type }), "workout-preset");
    b.append(image, name);
    grid.append(b);
  }
  return box("card stack workout-shortcuts", heading("Quick start"), grid);
}

function metrics(item) {
  const details = [];
  if (item.minutes) details.push(fmt(item.minutes) + " min");
  if (item.sets && item.reps) details.push(item.sets + " × " + item.reps + " reps");
  else if (item.sets) details.push(item.sets + " set" + (item.sets === 1 ? "" : "s"));
  else if (item.reps) details.push(item.reps + " reps");
  if (item.weight) details.push(fmt(item.weight) + " " + item.weightUnit);
  if (item.distance) details.push(fmt(item.distance) + " " + item.distanceUnit);
  if (item.type === "cardio" && item.minutes && item.distance)
    details.push(pace(item.minutes, item.distance, item.distanceUnit));
  return details.join(" · ");
}

function activityRow(ctx, item, inHistory = false) {
  const toggle = commitButton(
    null,
    null,
    async () => {
      await ctx.save([{ ...item, done: !item.done }]);
    },
    "workout-toggle",
  );
  toggle.setAttribute("aria-label", item.name + " completed");
  toggle.setAttribute("aria-pressed", String(item.done));
  toggle.title = item.done ? "Move back to planned" : "Mark complete";
  if (!item.done && item.day > today()) {
    toggle.disabled = true;
    toggle.title = "Complete this workout on or after its scheduled day";
  }
  if (item.done) toggle.append(icon("check", 15));
  const repeat = tool("Repeat " + item.name, "copy", () => {
    const next = shift(ctx.day, 1);
    const copy = { ...item, day: ctx.day === item.day && validDay(next) ? next : ctx.day, done: false };
    delete copy.id;
    editWorkout(ctx, copy);
  });
  const remove = commitButton(
    null,
    "trash",
    async () => {
      const body = stack(
        heading(item.name),
        hint(fullDate(item.day) + " · " + (item.done ? "Completed" : "Planned")),
      );
      if (await confirmAction("Delete workout?", body, "Delete workout", "danger")) {
        await ctx.remove([item.id]);
        toast("Workout deleted.");
      }
    },
    "icon",
  );
  remove.title = "Delete " + item.name;
  remove.setAttribute("aria-label", remove.title);
  const subtitle = [capitalize(item.type), item.muscle ? capitalize(item.muscle) : "", metrics(item)]
    .filter(Boolean)
    .join(" · ");
  const content = box(
    "workout-text",
    box(
      "workout-label",
      make("strong", "", item.name),
      !item.done ? make("span", "tone", "Planned") : null,
    ),
    hint(subtitle),
    item.note ? box("hint workout-note", item.note) : null,
  );
  const date = inHistory ? btn(fullDate(item.day), null, () => ctx.navigate(item.day), "subtle") : null;
  return box(
    "workout-item",
    date,
    toggle,
    content,
    box(
      "workout-actions",
      ctx.linked(
        "Workout",
        () => [item.name, item.day, subtitle, item.note].filter(Boolean).join("\n"),
        { node: content, compact: true },
      ),
      repeat,
      tool("Edit " + item.name, "edit", () => editWorkout(ctx, item)),
      remove,
    ),
  );
}

function dayPanel(ctx, all) {
  const items = all
    .filter((item) => item.day === ctx.day)
    .sort((a, b) => Number(a.done) - Number(b.done));
  const body = box(
    "card workout-list",
    row(
      heading(dateLabel(ctx.day)),
      tool("Add workout for " + fullDate(ctx.day), "plus", () => editWorkout(ctx)),
    ),
  );
  if (items.length) for (const item of items) body.append(activityRow(ctx, item));
  else
    body.append(
      box(
        "workout-empty",
        icon("barbell", 29),
        make("strong", "", "No workouts for this day"),
        hint("Choose a quick start or add a custom activity."),
      ),
    );
  return body;
}

function muscleSets(items) {
  const groups = new Map();
  for (const item of items) {
    if (!item.sets) continue;
    const name = item.muscle ? capitalize(item.muscle) : "Unspecified";
    groups.set(name, (groups.get(name) || 0) + item.sets);
  }
  const counts = [...groups].sort((a, b) => b[1] - a[1]);
  const content = box("workout-muscles", heading("Sets by primary muscle"));
  if (!counts.length) content.append(hint("Add sets to a completed strength exercise."));
  for (const [name, n] of counts) {
    const meter = make("span", "workout-meter", make("i"));
    meter.firstChild.style.width = (100 * n) / counts[0][1] + "%";
    content.append(box("workout-group", make("span", "", name), meter, make("strong", "", fmt(n))));
  }
  return content;
}

function dailyChart(ctx, points, label, display, lowerIsBetter) {
  const plot = box("workout-chart");
  plot.setAttribute("role", "group");
  plot.setAttribute("aria-label", label + " by date");
  const highest = peak(points, (p) => p.value);
  const positives = points.filter((p) => p.value > 0);
  const best = lowerIsBetter && positives.length ? Math.min(...positives.map((p) => p.value)) : highest;
  for (const { day, value } of points) {
    const b = btn(
      null,
      null,
      () => {
        ctx.root.scrollTop = 0;
        ctx.navigate(day);
      },
      "workout-bar",
    );
    b.disabled = !validDay(day);
    const amount = value > 0 ? display(value) : "No measurement";
    b.title = fullDate(day) + " · " + amount;
    b.setAttribute("aria-label", b.title);
    const bar = make("i");
    if (value > 0) {
      bar.style.height = (100 * value) / highest + "%";
      bar.className = value === best ? "workout-best" : "workout-value";
    }
    b.append(bar);
    plot.append(b);
  }
  const format = (day) => pretty(day, { month: "short", day: "numeric" });
  const legend =
    best > 0 ? (lowerIsBetter ? "Fastest" : "Highest") + " day · " + display(best) : "No measurements";
  return box(
    "workout-plot",
    row(heading(label + " by day"), hint(legend)),
    plot,
    row(hint(format(points[0].day)), hint(format(points.at(-1).day))),
  );
}

function report(ctx, records, type, previous) {
  const strength = type === "strength";
  const list = records.filter((item) => item.type === type);
  if (!list.length)
    return box(
      "workout-report-empty",
      icon(strength ? "barbell" : "heart", 23),
      hint("Complete a " + type + " workout to see trends for these 28 days."),
    );
  const names = [...new Set(list.map((item) => item.name))].sort((a, b) => a.localeCompare(b));
  const filter = select([["", "All " + type], ...names], names.length === 1 ? names[0] : "");
  filter.setAttribute("aria-label", "Filter by exercise");
  const unit = select(
    strength ? ["kg", "lb"] : ["km", "mi"],
    strength ? list[0].weightUnit : list[0].distanceUnit,
  );
  unit.setAttribute("aria-label", "Display units");
  const metricRow = box("workout-metrics");
  const chart = box("workout-graphs" + (strength ? " workout-strength" : ""));
  const comparison = box("");
  const hintText = hint();
  let selected = strength ? "Volume" : "Distance";
  function draw() {
    const items = list.filter((i) => !filter.value || i.name === filter.value);
    const scale = unit.value;
    const distance = (item) => convert(item.distance, item.distanceUnit, scale);
    const number = (n) => fmt(n) + " " + scale;
    const definitions = strength
      ? [
          ["Volume", (set) => sum(set, (i) => convert(volume(i), i.weightUnit, scale)), number],
          ["Estimated 1RM", (set) => peak(set, (i) => convert(oneRep(i), i.weightUnit, scale)), number],
          ["Sets", (set) => sum(set, (i) => i.sets), fmt],
        ]
      : [
          ["Distance", (set) => sum(set, distance), number],
          ["Duration", (set) => sum(set, (i) => i.minutes), (n) => fmt(n) + " min"],
          [
            "Pace",
            (set) => {
              const paired = set.filter((i) => i.minutes && i.distance);
              const n = sum(paired, (i) => i.minutes) / sum(paired, distance);
              return Number.isFinite(n) ? n : 0;
            },
            (n) => pace(n, 1, scale),
          ],
        ];
    if (!filter.value && selected === "Estimated 1RM") selected = "Volume";
    metricRow.replaceChildren();
    for (const [label, compute, display] of definitions) {
      const blocked = label === "Estimated 1RM" && !filter.value;
      const total = compute(items);
      const button = btn(
        null,
        null,
        () => {
          selected = label;
          draw();
          metricRow.querySelector("[aria-pressed=true]")?.focus({ preventScroll: true });
        },
        "workout-metric",
      );
      button.disabled = blocked;
      button.setAttribute("aria-pressed", String(label === selected));
      button.append(
        make("span", "", label),
        make("strong", "", blocked ? "Pick exercise" : total ? display(total) : "—"),
      );
      metricRow.append(button);
    }
    const [label, compute, display] = definitions.find(([name]) => name === selected);
    const points = Array.from({ length: 28 }, (_, i) => {
      const day = shift(ctx.day, i - 27);
      return { day, value: compute(items.filter((item) => item.day === day)) };
    });
    chart.replaceChildren(dailyChart(ctx, points, label, display, label === "Pace"));
    if (strength) chart.append(muscleSets(items));
    const prior = previous.filter(
      (entry) => entry.type === type && (!filter.value || entry.name === filter.value),
    );
    comparison.replaceChildren(
      progressComparison(label, points, compute(prior), display, !!filter.value),
    );
    hintText.textContent = strength
      ? "Volume is weight × sets × reps. Pick one exercise to see its best estimated one-rep max. The Epley estimate assumes near-maximal effort for 2–10 reps. Singles use the recorded load."
      : "Pace is minutes per " +
        scale +
        " for entries with both time and distance. Pick one exercise to compare similar activities.";
  }
  filter.onchange = draw;
  unit.onchange = draw;
  draw();
  return box(
    "stack",
    box("workout-report-head", box("workout-filters", filter, unit), metricRow),
    chart,
    comparison,
    hintText,
  );
}

function history(ctx, records) {
  if (!records.length)
    return box(
      "workout-report-empty",
      icon("clock", 23),
      hint("Completed workouts for these 28 days appear here."),
    );
  const content = box("workout-history");
  let count = 0;
  const more = btn("Show more", "down", add, "subtle");
  function add() {
    more.remove();
    for (const item of records.slice(count, count + 8)) content.append(activityRow(ctx, item, true));
    count += 8;
    if (count < records.length) content.append(more);
  }
  add();
  return content;
}

function progressPanel(ctx, all) {
  const start = shift(ctx.day, -27);
  const records = all.filter((i) => i.done && i.day >= start && i.day <= ctx.day).reverse();
  const previousStart = shift(start, -28);
  const previous = all.filter((entry) => entry.done && entry.day >= previousStart && entry.day < start);
  const newest = records[0]?.type;
  const content = box("workout-report-content");
  function draw(value) {
    content.replaceChildren(
      value === "history" ? history(ctx, records) : report(ctx, records, value, previous),
    );
  }
  const current = ["strength", "cardio"].includes(newest) ? newest : "history";
  const tabs = switcher(
    "Training report",
    [
      ["history", "History"],
      ["strength", "Strength"],
      ["cardio", "Cardio"],
    ],
    current,
    draw,
  );
  draw(current);
  return box(
    "card stack workout-report",
    box(
      "workout-nav",
      tabs,
      hint("28 days through " + fullDate(ctx.day)),
      progressionAction(ctx, records, metrics),
    ),
    content,
  );
}

// The model sees a request and a proposed date range. It never receives
// existing activity, wearable measurements or notes from this view.
function draftWeek(ctx) {
  const days = Array.from({ length: 7 }, (_, i) => shift(ctx.day, i)).filter(validDay);
  const request = editArea(
    "",
    "Two short walks and gentle mobility at home, with rest days between.",
    1000,
    3,
  );
  request.id = "workout-request";
  const duration = numberField(30, 5, 180, 1);
  duration.id = "workout-duration";
  modelForm(ctx, {
    feature: "workouts",
    title: "Plan workouts with AI",
    body: stack(
      field("Activities, equipment and preferences", request),
      box(
        "workout-pair",
        field("Minutes per session at most", duration),
        box(
          "stack",
          heading("Planning window"),
          hint(fullDate(days[0]) + " – " + fullDate(days.at(-1))),
        ),
      ),
      hint(
        "Existing records and health readings stay private. Review AI suggestions for suitability before saving. This is not medical advice.",
      ),
    ),
    prompt: () => {
      const description = request.value.trim();
      if (!description) throw Error("Describe the activities you want to schedule.");
      if (!duration.checkValidity()) throw Error("Choose a maximum between 5 and 180 minutes.");
      return [
        "Draft a simple activity schedule using only the requested activities. Allow rest days. Avoid medical claims and training load recommendations.",
        "Return JSON with an items array of one to seven records. Each has day (YYYY-MM-DD), name (short activity name), type (strength, cardio, mobility, sport or other), and minutes (positive integer).",
        "Use at most one activity per date. Choose from " +
          days.join(", ") +
          ". Maximum minutes per session is " +
          duration.value +
          ".",
        "User request: " + description,
      ].join("\n");
    },
    review: (text, origin, back) => {
      const limit = duration.valueAsNumber;
      const dates = new Set();
      const items = listFromModel(text, days.length).map((item) => {
        if (
          !days.includes(item.day) ||
          dates.has(item.day) ||
          !types.includes(item.type) ||
          !Number.isInteger(item.minutes) ||
          item.minutes < 1 ||
          item.minutes > limit
        )
          throw Error(
            "The draft has an unexpected date, activity type or duration. Try a shorter request.",
          );
        const name = plain(item.name);
        if (/[\r\n\t]/.test(name)) throw Error("The activity name must fit on one line.");
        dates.add(item.day);
        return { day: item.day, name, type: item.type, minutes: item.minutes };
      });
      reviewWeek(ctx, items, days, limit, origin, back);
    },
  });
}

function reviewWeek(ctx, items, days, limit, origin, back) {
  const rows = items
    .sort((a, b) => a.day.localeCompare(b.day))
    .map((item) => {
      const keep = Object.assign(make("input"), { type: "checkbox", checked: true });
      const day = select(
        days.map((d) => [d, dateLabel(d)]),
        item.day,
      );
      const name = input("Activity", item.name);
      Object.assign(name, { maxLength: 180, required: true });
      const type = select(choices(types), item.type);
      const minutes = numberField(item.minutes, 1, limit, 1);
      const conflicts = hint("");
      const occupied = () => ctx.entries.filter((e) => e.kind === "workout" && e.day === day.value);
      const duplicate = () =>
        occupied().some((e) => e.name.toLocaleLowerCase() === name.value.trim().toLocaleLowerCase());
      function check() {
        const count = occupied().length;
        conflicts.hidden = !count || !keep.checked;
        conflicts.textContent = duplicate()
          ? "This workout is already on this date. Change it or uncheck the row."
          : count + " other activity entries on this date.";
        for (const fieldControl of [name, day, type, minutes]) fieldControl.disabled = !keep.checked;
      }
      keep.onchange = day.onchange = name.oninput = check;
      check();
      return {
        view: box(
          "card stack workout-suggestion",
          make("label", "row", keep, heading("Include activity")),
          box("workout-pair", field("Activity", name), field("Date", day)),
          box("workout-pair", field("Type", type), field("Minutes", minutes)),
          conflicts,
        ),
        record() {
          if (!keep.checked) return null;
          if (!name.value.trim() || !requireValid(name, minutes))
            throw Error("Review the name and minutes for each selected activity.");
          if (duplicate()) throw Error("Remove duplicate activities before saving.");
          return {
            kind: "workout",
            day: day.value,
            type: type.value,
            name: name.value.trim(),
            minutes: minutes.valueAsNumber,
            done: false,
            sets: 0,
            reps: 0,
            weight: 0,
            weightUnit: "kg",
            distance: 0,
            distanceUnit: "km",
            muscle: "",
            note: "",
          };
        },
      };
    });
  const save = commitButton("Add to plan", "calendar", async () => {
    const records = rows.map((r) => r.record()).filter(Boolean);
    if (!records.length) return toast("Choose at least one activity.");
    if (new Set(records.map((r) => r.day)).size !== records.length)
      return toast("Use one date per activity in this draft.");
    await ctx.save(records);
    if (!(await closeAfterSave(ctx, save, records.map((r) => r.day).sort()[0]))) return;
    toast(records.length === 1 ? "Workout planned." : records.length + " workouts planned.");
  });
  save.id = "workout-approve";
  modal(
    "Review planned workouts",
    stack(
      hint(
        "AI draft · " +
          origin +
          " · Edit or uncheck activities. Only checked rows are saved as planned workouts.",
      ),
      ...rows.map((r) => r.view),
    ),
    [btn("Cancel", null, closeModal), btn("Back", "back", back), save],
    "wide",
  );
}

export function renderWorkouts(ctx) {
  const all = ctx.entries.filter((item) => item.kind === "workout");
  const actions = box(
    "workout-page-actions",
    ctx.go
      ? btn(
          "Year view",
          "calendar",
          async () => {
            const { showActivity } = await import("./insights.js");
            showActivity();
            await ctx.go("insights", ctx.day);
          },
          "secondary",
        )
      : null,
    btn("Plan with AI", "sparkle", () => draftWeek(ctx), "secondary"),
    btn("Add workout", "plus", () => editWorkout(ctx), "primary"),
  );
  ctx.root.replaceChildren(
    box(
      "page stack workout-page",
      section("Workouts", "Plan activities, log completed exercises and track progress.", actions),
      weekPanel(ctx, all),
      box("workout-center", dayPanel(ctx, all), quickPanel(ctx)),
      progressPanel(ctx, all),
    ),
  );
}
