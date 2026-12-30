// Read-only activity summaries, local recovery entries and reviewed CSV imports.
// Only presentation choices survive a view change. Health data stays in the planner.
import {
  make,
  box,
  row,
  stack,
  para,
  hint,
  heading,
  spacer,
  btn,
  tool,
  field,
  input,
  group,
  toast,
  problem,
  modal,
  closeModal,
  confirmAction,
  commitButton,
  editArea,
  requireValid,
} from "./kit.js";
import { icon } from "./icons.js";
import { today, shift, dateOf, pretty, validDay, capitalize, nextMonth } from "./dates.js";
import { dateStepper } from "./planner.js";
import { elapsedSleep, windowStats } from "./daily-plan.js";
import { transferPanel } from "./health-transfer.js";

const menu = [
  ["activity", "Activity", "chart"],
  ["recovery", "Recovery", "heart"],
  ["sources", "Sources", "file"],
];
const types = ["strength", "cardio", "mobility", "sport", "other"];
const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const tones = ["accent", "water", "mint", "flame", "soft"];
const ratings = ["energy", "stress"];
const dayLabel = new Intl.DateTimeFormat("en-US", { weekday: "short", month: "short", day: "numeric" });
const shortDate = (d) => dayLabel.format(dateOf(d));
const longDate = (d) => pretty(d, { month: "short", day: "numeric", year: "numeric" });
const duration = (minutes) => {
  if (minutes < 60) return minutes + "m";
  return Math.floor(minutes / 60) + "h" + (minutes % 60 ? " " + (minutes % 60) + "m" : "");
};
const milesToKm = 1.609344;
const km = (w) => w.distance * (w.distanceUnit === "mi" ? milesToKm : 1);
const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const fmt = (n) => number.format(n);
const count = (n, label) => fmt(n) + " " + label + (n === 1 ? "" : "s");
const panel = (cls, ...kids) => box("iv-panel " + cls, ...kids);
const muted = (...kids) => make("span", "iv-muted", ...kids);
const strong = (...kids) => make("strong", "", ...kids);
const head = (text, extra = null) => box("iv-head", heading(text), extra);
const dayButton = (ctx, day, text) => btn(text, "calendar", () => ctx.go("workouts", day), "iv-inline");
const color = (element, variable) => {
  element.style.setProperty("--iv-color", "var(--" + variable + ")");
  return element;
};
let tab = "activity";
let distanceUnit = "km";
let historyLength = 14;

function distance(kilometers) {
  if (!kilometers) return "—";
  const value = kilometers / (distanceUnit === "mi" ? milesToKm : 1);
  return (value < 0.01 ? "<0.01" : fmt(value)) + " " + distanceUnit;
}

function yearControl(ctx) {
  const year = Number(ctx.day.slice(0, 4));
  const back = tool("Previous year", "left", () => ctx.navigate(nextMonth(ctx.day, -12)));
  const forward = tool("Next year", "right", () => ctx.navigate(nextMonth(ctx.day, 12)));
  back.disabled = year <= 100;
  forward.disabled = year >= 9998;
  const reset =
    year !== Number(today().slice(0, 4))
      ? btn("This year", null, () => ctx.navigate(today()), "subtle")
      : null;
  return box("iv-year", back, strong(ctx.day.slice(0, 4)), forward, reset);
}

function choose(ctx, value) {
  tab = value;
  ctx.root.scrollTop = 0;
  return renderInsights(ctx);
}

function summarize(entries, year) {
  const workouts = entries.filter((w) => w.kind === "workout" && w.day.startsWith(year + "-") && w.done);
  const days = new Map();
  const totals = months.map(() => ({ minutes: 0, sessions: 0 }));
  let minutes = 0,
    kilometers = 0,
    longest = null;
  for (const w of workouts) {
    minutes += w.minutes;
    kilometers += km(w);
    const at = days.get(w.day) || { minutes: 0, sessions: 0 };
    days.set(w.day, at);
    const monthTotal = totals[Number(w.day.slice(5, 7)) - 1];
    for (const summary of [at, monthTotal]) {
      summary.sessions++;
      summary.minutes += w.minutes;
    }
    if (w.minutes && (!longest || longest.minutes < w.minutes)) longest = w;
  }
  let prev = null,
    run = 0,
    bestRun = 0,
    runEnd = null,
    busiest = null;
  for (const day of [...days.keys()].sort()) {
    run = prev && shift(prev, 1) === day ? run + 1 : 1;
    if (run > bestRun) {
      bestRun = run;
      runEnd = day;
    }
    const record = days.get(day);
    if (
      !busiest ||
      record.minutes > busiest.minutes ||
      (record.minutes === busiest.minutes && record.sessions > busiest.sessions)
    ) {
      busiest = { ...record, day };
    }
    prev = day;
  }
  return { workouts, days, totals, minutes, kilometers, longest, bestRun, runEnd, busiest };
}

function stats(data, rerender) {
  const unit = btn(
    distanceUnit === "km" ? "mi" : "km",
    "refresh",
    () => {
      distanceUnit = distanceUnit === "km" ? "mi" : "km";
      rerender();
    },
    "iv-switch-distance",
  );
  unit.title = distanceUnit === "km" ? "Show miles" : "Show kilometers";
  unit.setAttribute("aria-label", unit.title);
  const cards = [
    ["Sessions", fmt(data.workouts.length), "barbell"],
    ["Active days", fmt(data.days.size), "calendar"],
    ["Training time", duration(data.minutes), "clock"],
    ["Distance", distance(data.kilometers), "arrow", unit],
  ];
  return panel(
    "iv-stats",
    ...cards.map(([label, value, glyph, action], i) =>
      color(
        box(
          "iv-stat",
          box("iv-label", icon(glyph, 16), label, action),
          make("div", "iv-stat-value", value),
        ),
        tones[i],
      ),
    ),
  );
}

function heatmap(ctx, year, days) {
  const start = year + "-01-01";
  const startOffset = (dateOf(start).getDay() + 6) % 7;
  const length = validDay(year + "-02-29") ? 366 : 365;
  const chart = box("iv-grid");
  const buttons = [];
  chart.style.setProperty("--weeks", String(Math.ceil((length + startOffset) / 7)));
  chart.setAttribute("role", "group");
  chart.setAttribute(
    "aria-label",
    "Daily workouts in " + year + ". Use arrow keys to explore and Enter to open a day.",
  );
  const readout = box("iv-readout");
  function place(el, column, line) {
    el.style.gridColumn = String(column);
    el.style.gridRow = String(line);
    chart.append(el);
  }
  ["Mon", "Wed", "Fri", "Sun"].forEach((name, i) => {
    place(make("span", "iv-axis", name), 1, 2 + i * 2);
  });
  function describe(day) {
    const at = days.get(day);
    return (
      shortDate(day) +
      " · " +
      (at ? count(at.sessions, "session") + " · " + duration(at.minutes) : "No completed workouts")
    );
  }
  function show(day) {
    readout.replaceChildren(icon("calendar", 14), muted(describe(day)));
  }
  const now = today();
  let index = 0;
  for (let i = 0; i < length; i++) {
    const day = shift(start, i);
    const col = 2 + Math.floor((i + startOffset) / 7);
    if (day.endsWith("-01")) {
      const month = Number(day.slice(5, 7)) - 1;
      place(make("span", "iv-axis iv-month-label", months[month]), col, 1);
    }
    const at = days.get(day);
    const level = !at ? 0 : at.minutes < 30 ? 1 : at.minutes < 60 ? 2 : at.minutes < 120 ? 3 : 4;
    const b = btn("", null, () => ctx.go("workouts", day), "iv-cell");
    b.dataset.day = day;
    b.dataset.level = String(level);
    b.title = describe(day) + " · Open workouts";
    b.setAttribute("aria-label", b.title);
    if (day === now) b.setAttribute("aria-current", "date");
    if (day === ctx.day) index = i;
    if (day > now && !at) b.classList.add("iv-future");
    b.tabIndex = day === ctx.day ? 0 : -1;
    b.onmouseenter = () => show(day);
    b.onfocus = () => {
      buttons[index].tabIndex = -1;
      index = i;
      b.tabIndex = 0;
      show(day);
    };
    b.onkeydown = (event) => {
      const next = {
        ArrowUp: i - 1,
        ArrowDown: i + 1,
        ArrowLeft: i - 7,
        ArrowRight: i + 7,
        Home: 0,
        End: length - 1,
      };
      if (Object.hasOwn(next, event.key)) {
        event.preventDefault();
        buttons[next[event.key]]?.focus();
      }
    };
    buttons.push(b);
    place(b, col, 2 + ((i + startOffset) % 7));
  }
  chart.onmouseleave = () => show(buttons[index].dataset.day);
  show(ctx.day);
  const legend = box("iv-legend", muted("Less"));
  ["No sessions", "Under 30 minutes", "30–59 minutes", "60–119 minutes", "2 hours or more"].forEach(
    (label, i) => {
      const key = make("span", "iv-cell");
      key.dataset.level = String(i);
      key.title = label;
      legend.append(key);
    },
  );
  legend.append(muted("More"));
  return panel(
    "iv-calendar",
    head("Activity calendar", muted("Minutes per day")),
    box("iv-grid-scroll", chart),
    box("iv-caption", readout, legend),
  );
}

function highlights(ctx, data) {
  const { busiest, longest, runEnd, bestRun } = data;
  const main = panel("iv-highlights", head("Highlights", icon("flame", 18)));
  if (!busiest) {
    main.append(muted("Complete a workout to see your most active day and longest streak."));
    return main;
  }
  function detail(label, when, value, day) {
    const b = btn("", null, () => ctx.go("workouts", day), "iv-highlight");
    b.append(box("iv-detail", strong(label), muted(when)), strong(value));
    b.title = "Open " + longDate(day);
    return b;
  }
  main.append(
    detail(
      "Most active day",
      shortDate(busiest.day),
      busiest.minutes ? duration(busiest.minutes) : count(busiest.sessions, "session"),
      busiest.day,
    ),
  );
  if (longest)
    main.append(
      detail("Longest session", shortDate(longest.day), duration(longest.minutes), longest.day),
    );
  main.append(detail("Longest streak", "To " + shortDate(runEnd), count(bestRun, "day"), runEnd));
  return main;
}

function monthly(totals, onChange, active) {
  const peak = Math.max(...totals.map((t) => t.minutes));
  const max = Math.max(60, Math.ceil(peak / 60) * 60);
  const hours = box("iv-hours");
  const axis = box("iv-y-labels", muted(fmt(max / 60) + "h"), muted(fmt(max / 120) + "h"), muted("0"));
  const listing = box("iv-bars");
  const tooltip = muted("Choose a month to filter the list");
  const describe = (i) =>
    months[i] + " · " + duration(totals[i].minutes) + " · " + count(totals[i].sessions, "session");
  const reset = () =>
    (tooltip.textContent = active === null ? "Choose a month to filter the list" : describe(active));
  listing.onmouseleave = reset;
  reset();
  totals.forEach(({ minutes }, i) => {
    const fill = box("iv-bar");
    fill.style.setProperty("--amount", (100 * minutes) / max + "%");
    if (minutes) fill.classList.add("iv-filled");
    const b = btn("", null, () => onChange(active === i ? null : i, i), "iv-month");
    b.dataset.month = String(i + 1);
    b.setAttribute("aria-pressed", String(active === i));
    b.title = describe(i);
    b.setAttribute("aria-label", b.title);
    b.append(box("iv-bar-track", fill), muted(months[i]));
    b.onfocus = b.onmouseenter = () => (tooltip.textContent = describe(i));
    b.onblur = reset;
    listing.append(b);
  });
  hours.append(axis, listing);
  return panel("iv-monthly", head("Hours by month", tooltip), hours);
}

function breakdown(workouts, month) {
  const sum = workouts.reduce((n, w) => n + w.minutes, 0);
  const label = month === null ? "Time by activity" : "Time by activity · " + months[month];
  const card = panel("iv-split", head(label, muted(duration(sum))));
  if (!sum) {
    card.append(muted("Add minutes to a completed workout to see how your time breaks down."));
    return card;
  }
  const track = box("iv-track");
  const labels = box("iv-type-list");
  for (const [i, type] of types.entries()) {
    const minutes = workouts.filter((w) => w.type === type).reduce((n, w) => n + w.minutes, 0);
    if (!minutes) continue;
    const segment = color(box("iv-segment"), tones[i]);
    const percent = (minutes / sum) * 100;
    segment.style.flexGrow = String(minutes);
    segment.title = capitalize(type) + " · " + fmt(percent) + "%";
    track.append(segment);
    labels.append(
      color(
        box(
          "iv-type",
          box("iv-dot"),
          capitalize(type),
          spacer(),
          muted(fmt(percent) + "%"),
          strong(duration(minutes)),
        ),
        tones[i],
      ),
    );
  }
  card.append(track, labels);
  return card;
}

function workoutLog(ctx, workouts, month, reset) {
  const entries = [...workouts].reverse();
  const list = panel(
    "iv-log",
    head(
      month === null ? "Completed workouts" : months[month] + " workouts",
      month === null
        ? dayButton(ctx, ctx.day, "Open workouts")
        : btn("All months", "close", reset, "iv-inline"),
    ),
  );
  if (!entries.length) {
    list.append(muted("No completed workouts in this period. Planned workouts are excluded."));
    return list;
  }
  let shown = 0;
  const more = btn("Show more", "down", append, "iv-inline");
  function append() {
    more.remove();
    for (const w of entries.slice(shown, shown + 8)) {
      const b = btn("", null, () => ctx.go("workouts", w.day), "iv-session");
      b.append(
        muted(shortDate(w.day)),
        strong(w.name),
        muted(capitalize(w.type)),
        muted(distance(km(w))),
        strong(duration(w.minutes)),
        icon("right", 15),
      );
      b.title = w.name + " · Open " + longDate(w.day);
      list.append(b);
      shown++;
    }
    if (shown < entries.length) list.append(more);
  }
  append();
  return list;
}

async function activity(ctx, stage) {
  const year = ctx.day.slice(0, 4);
  stage.append(panel("iv-loading", muted("Reading local workouts…")));
  const { entries } = await ctx.api("planner", {
    start: year + "-01-01",
    end: year + "-12-31",
    anchor: ctx.day,
  });
  if (!stage.isConnected) return;
  const data = summarize(entries, year);
  let month = null;
  const charts = box("iv-columns");
  function updateLog() {
    const filtered =
      month === null
        ? data.workouts
        : data.workouts.filter((w) => Number(w.day.slice(5, 7)) === month + 1);
    charts.replaceChildren(monthly(data.totals, change, month), breakdown(filtered, month));
    const log = workoutLog(ctx, filtered, month, () => change(null, month));
    if (charts.nextElementSibling) charts.nextElementSibling.replaceWith(log);
    else stage.append(log);
  }
  function change(which, origin) {
    month = which;
    updateLog();
    charts.querySelectorAll(".iv-month")[origin].focus({ preventScroll: true });
  }
  function toggleUnits() {
    const summary = stats(data, toggleUnits);
    stage.querySelector(".iv-stats").replaceWith(summary);
    summary.querySelector(".iv-switch-distance").focus({ preventScroll: true });
    if (data.workouts.length) updateLog();
  }
  stage.replaceChildren(
    stats(data, toggleUnits),
    box("iv-columns", heatmap(ctx, year, data.days), highlights(ctx, data)),
  );
  if (data.workouts.length) {
    stage.append(charts);
    updateLog();
  } else {
    const welcome = panel(
      "iv-welcome",
      box(
        "iv-detail",
        strong("No completed workouts in " + year),
        muted("Mark a workout complete or review an export from a tracker."),
      ),
      box(
        "iv-actions",
        dayButton(ctx, ctx.day, "Workouts"),
        btn("Import CSV", "file", () => choose(ctx, "sources"), "primary"),
      ),
    );
    stage.prepend(welcome);
  }
}

const measures = {
  sleep: { name: "Sleep", glyph: "clock", tone: "accent", format: duration, limit: 1440 },
  hr: {
    name: "Resting heart rate",
    glyph: "heart",
    tone: "flame",
    format: (n) => fmt(n) + " bpm",
    limit: 300,
  },
  hrv: {
    name: "Heart rate variability",
    glyph: "wave",
    tone: "water",
    format: (n) => fmt(n) + " ms",
    limit: 2000,
  },
  energy: { name: "Energy", glyph: "bolt", tone: "mint", format: (n) => fmt(n) + "/5", limit: 5 },
  stress: { name: "Stress", glyph: "focus", tone: "flame", format: (n) => fmt(n) + "/5", limit: 5 },
};
const keys = Object.keys(measures);
const reading = (record, key) => (record?.[key] ? measures[key].format(record[key]) : "—");

function metricInput(value, placeholder, min, max, name) {
  const control = input(placeholder, value || "", "number");
  Object.assign(control, { min, max, step: 1, name });
  return control;
}

function rating(key, value) {
  const grid = box("iv-rating");
  const descriptor = make("span", "", measures[key].name);
  const buttons = box("iv-rating-buttons");
  buttons.setAttribute("role", "group");
  buttons.setAttribute("aria-label", measures[key].name);
  const labels = ["Very low", "Low", "Moderate", "High", "Very high"];
  const caption = make("span", "hint");
  function sync() {
    caption.textContent = value ? labels[value - 1] : "Unrecorded";
    [...buttons.children].forEach((b, i) => b.setAttribute("aria-pressed", String(value === i + 1)));
  }
  labels.forEach((label, i) => {
    const b = btn(
      String(i + 1),
      null,
      () => {
        value = value === i + 1 ? 0 : i + 1;
        sync();
      },
      "",
    );
    b.title = label;
    b.setAttribute("aria-label", measures[key].name + " " + (i + 1) + " · " + label);
    buttons.append(b);
  });
  sync();
  grid.append(row(descriptor, caption), buttons);
  return { control: grid, get: () => value };
}

function sleepCalculator(hours, minutes) {
  const bed = Object.assign(input("", "", "time"), { name: "sleepStart" });
  const wake = Object.assign(input("", "", "time"), { name: "sleepEnd" });
  const awake = metricInput(0, "0", 0, 1439, "sleepAwake");
  const preview = hint();
  preview.setAttribute("role", "status");
  const use = btn("Use duration", "check", () => {
    if (!update()) return;
    const value = calculate();
    hours.value = Math.floor(value / 60);
    minutes.value = value % 60;
    hours.dispatchEvent(new Event("input"));
    details.open = false;
    hours.focus();
  });
  const details = make(
    "details",
    "iv-sleep-calc",
    make("summary", "", "Calculate sleep time"),
    stack(
      hint(
        "Use the check-in date as the wake date. An earlier wake time crosses midnight. Only the applied duration is saved.",
      ),
      box("pair", field("Fell asleep", bed), field("Woke up", wake)),
      field("Minutes awake in between", awake),
      row(preview, use),
      hint("This uses clock times. Adjust the hours manually for daylight saving or time zone changes."),
    ),
  );
  function calculate() {
    return elapsedSleep(bed.value, wake.value, awake.value ? awake.valueAsNumber : 0);
  }
  function update() {
    use.disabled = true;
    try {
      if (!awake.validity.valid) throw Error("Enter a whole number of minutes awake.");
      preview.textContent =
        bed.value && wake.value ? duration(calculate()) + " asleep" : "Choose both times.";
      use.disabled = !bed.value || !wake.value;
    } catch (error) {
      preview.textContent = error.message;
    }
    return !use.disabled;
  }
  for (const element of [bed, wake, awake]) element.oninput = element.onchange = update;
  update();
  return details;
}

function editCheckin(ctx, record) {
  const day = record?.day || ctx.day;
  if (day > today()) return toast("Choose today or a past date to record your check-in.");
  const sleep = record?.sleep || 0;
  const hours = metricInput(Math.floor(sleep / 60), "Hours", 0, 24, "sleepHours");
  const minutes = metricInput(sleep % 60, "Minutes", 0, 59, "sleepMinutes");
  const hr = metricInput(record?.hr, "bpm", 1, measures.hr.limit, "restingHeartRate");
  const hrv = metricInput(record?.hrv, "ms", 1, measures.hrv.limit, "heartRateVariability");
  const energy = rating("energy", record?.energy || 0);
  const stress = rating("stress", record?.stress || 0);
  const note = editArea(record?.note || "", "Optional context for this day", 2000, 2);
  const save = commitButton(record ? "Save changes" : "Save check-in", "check", async () => {
    if (!requireValid(hours, minutes, hr, hrv)) return;
    const item = {
      ...record,
      kind: "recovery",
      day,
      sleep: Number(hours.value) * 60 + Number(minutes.value),
      hr: Number(hr.value),
      hrv: Number(hrv.value),
      energy: energy.get(),
      stress: stress.get(),
      note: note.value,
    };
    if (item.sleep > measures.sleep.limit) return toast("Sleep can total up to 24 hours.");
    if (!keys.some((k) => item[k] > 0)) return toast("Enter at least one reading or rating.");
    await ctx.save([item]);
    if (save.isConnected) closeModal();
  });
  const remove = record
    ? commitButton(
        "Delete",
        "trash",
        async () => {
          const yes = await confirmAction(
            "Delete check-in?",
            para("This removes the recovery readings and note for " + longDate(day) + "."),
            "Delete",
            "danger",
          );
          if (yes) await ctx.remove([record.id]);
        },
        "danger",
      )
    : null;
  modal(
    record ? "Edit check-in" : "Daily check-in",
    stack(
      row(strong(longDate(day)), hint("Leave unknown values blank.")),
      box("pair", field("Sleep hours", hours), field("Sleep minutes", minutes)),
      sleepCalculator(hours, minutes),
      box("pair", field("Resting HR (bpm)", hr), field("HRV (ms)", hrv)),
      hint("Use a consistent device and HRV method. Different trackers may use different measures."),
      box("pair", energy.control, stress.control),
      hint("Choose 1 for very low through 5 for very high. Select again to clear."),
      field("Notes", note),
    ),
    [remove, spacer(), btn("Cancel", null, closeModal), save].filter(Boolean),
    "wide",
  );
  const clearWarning = () => {
    document.getElementById("dialog-status").hidden = true;
  };
  [hours, minutes, hr, hrv].forEach((control) => (control.oninput = clearWarning));
  [energy, stress].forEach((scale) => (scale.control.onclick = clearWarning));
  hours.focus();
}

// A gap is a missing reading, never a zero. Dots are the recorded samples.
function sparkline(days, key) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 240 60");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("role", "img");
  svg.classList.add("iv-trend");
  const samples = days.map((entry) => entry?.[key] || 0);
  const max = ratings.includes(key) ? 5 : Math.max(...samples, 1);
  const labels = [];
  let path = "",
    previous = false;
  const points = [];
  samples.forEach((n, i) => {
    if (!n) {
      previous = false;
      return;
    }
    const x = 4 + (232 * i) / (days.length - 1);
    const y = 56 - (52 * n) / max;
    path += (previous ? "L" : "M") + x + " " + y;
    previous = true;
    const point = document.createElementNS(ns, "circle");
    point.setAttribute("cx", String(x));
    point.setAttribute("cy", String(y));
    point.setAttribute("r", "2.4");
    const label = document.createElementNS(ns, "title");
    label.textContent = shortDate(days[i].day) + " · " + reading(days[i], key);
    point.append(label);
    points.push(point);
    labels.push(label.textContent);
  });
  const line = document.createElementNS(ns, "path");
  line.setAttribute("d", path);
  line.setAttribute("fill", "none");
  line.setAttribute("vector-effect", "non-scaling-stroke");
  svg.append(line, ...points);
  svg.setAttribute("aria-label", measures[key].name + ". " + labels.join(", "));
  return svg;
}

function metricCard(days, key) {
  const m = measures[key];
  const { count: samples, average } = windowStats(days, key);
  const chart = samples ? sparkline(days, key) : box("iv-no-trend", muted("No readings"));
  const text = samples
    ? "Avg " +
      m.format(key === "sleep" ? Math.round(average) : Math.round(average * 10) / 10) +
      " · " +
      count(samples, "day")
    : "Only recorded days count";
  return color(
    panel(
      "iv-measure",
      box("iv-label", icon(m.glyph, 16), m.name),
      box("iv-stat-value", reading(days.at(-1), key)),
      chart,
      muted(text),
    ),
    m.tone,
  );
}

function feelingCard(days) {
  const card = panel("iv-measure iv-feelings");
  for (const key of ratings) {
    const m = measures[key];
    const line = box("iv-label", icon(m.glyph, 15), m.name, spacer(), strong(reading(days.at(-1), key)));
    const chart = days.some((entry) => entry?.[key])
      ? sparkline(days, key)
      : box("iv-no-trend", muted("No ratings"));
    card.append(color(box("iv-feeling", line, chart), m.tone));
  }
  return card;
}

function checkinTable(ctx, list) {
  const log = panel("iv-checkins", head("Recent check-ins", muted(count(list.length, "day"))));
  if (!list.length) {
    log.append(
      box(
        "iv-welcome",
        muted("Log sleep, resting pulse, HRV or your own ratings to see trends over time."),
        btn("Import CSV", "file", () => choose(ctx, "sources"), "secondary"),
      ),
    );
    return log;
  }
  const table = box("iv-table");
  table.append(
    box(
      "iv-checkin-line iv-tablehead",
      ...["Day", "Sleep", "Resting HR", "HRV", "Energy", "Stress", ""].map((t) => muted(t)),
    ),
  );
  for (const record of list) {
    const edit = btn("", null, () => editCheckin(ctx, record), "iv-checkin-line");
    edit.dataset.day = record.day;
    edit.append(
      strong(shortDate(record.day)),
      ...keys.map((k) => make("span", "", reading(record, k))),
      icon("edit", 15),
    );
    edit.title = "Edit check-in · " + longDate(record.day);
    table.append(edit);
  }
  log.append(box("iv-table-scroll", table));
  return log;
}

function comparison(ctx, list, index, first) {
  const prior = shift(first, -list.length);
  const previous = list.map((_, i) => index.get(shift(prior, i)));
  const sleep = windowStats(list, "sleep");
  if (![...list, ...previous].some(Boolean)) return null;
  const span =
    sleep.count < 2
      ? "Record at least two nights in this period to see a sleep range."
      : sleep.low === sleep.high
        ? "Sleep held at " + duration(sleep.low) + " for " + sleep.count + " recorded nights."
        : "Sleep ranged from " +
          duration(sleep.low) +
          " to " +
          duration(sleep.high) +
          " over " +
          count(sleep.count, "night") +
          ".";
  const table = make("table", "iv-comparison");
  const title = make(
    "caption",
    "",
    longDate(first) +
      " – " +
      longDate(ctx.day) +
      " compared with " +
      longDate(prior) +
      " – " +
      longDate(shift(first, -1)),
  );
  const body = make("tbody");
  table.append(
    title,
    make(
      "thead",
      "",
      make(
        "tr",
        "",
        ...["Measure", "Current average", "Prior average", "Change"].map((text) => make("th", "", text)),
      ),
    ),
    body,
  );
  for (const key of keys) {
    const measure = measures[key];
    const now = windowStats(list, key);
    const before = windowStats(previous, key);
    const round = (n) => (key === "sleep" ? Math.round(n) : Math.round(n * 10) / 10);
    function cell(value) {
      if (!value.count) return make("td", "", muted("No reading"));
      return make("td", "", measure.format(round(value.average)), muted(count(value.count, "day")));
    }
    let delta = "—";
    if (now.count >= 2 && before.count >= 2) {
      const diff = round(round(now.average) - round(before.average));
      const amount = ratings.includes(key)
        ? fmt(Math.abs(diff)) + " pts"
        : measure.format(Math.abs(diff));
      delta = diff ? (diff > 0 ? "+" : "−") + amount : "Same";
    }
    body.append(
      make(
        "tr",
        "",
        make("th", "", key === "hr" ? "Resting HR" : key === "hrv" ? "HRV" : measure.name),
        cell(now),
        cell(before),
        make("td", "", delta),
      ),
    );
  }
  return panel(
    "iv-comparison-panel",
    head("Recovery trends", muted(span)),
    box("iv-table-scroll", table),
    muted(
      "A change needs at least two recorded days per period. Missing days are excluded. These comparisons describe your records and do not assess health or readiness.",
    ),
  );
}

function recovery(ctx, stage) {
  const index = new Map(ctx.entries.filter((e) => e.kind === "recovery").map((e) => [e.day, e]));
  const current = index.get(ctx.day);
  const action = btn(
    current ? "Edit check-in" : "Add check-in",
    current ? "edit" : "plus",
    () => editCheckin(ctx, current),
    "primary",
  );
  const range = group(
    [
      [7, "7 days"],
      [14, "14 days"],
      [30, "30 days"],
    ],
    historyLength,
    (n) => {
      historyLength = n;
      recovery(ctx, stage);
    },
  );
  action.disabled = ctx.day > today();
  const description = action.disabled
    ? "Choose today or an earlier date."
    : current?.note ||
      (current ? "Your recorded readings are shown below." : "No check-in for this day.");
  const list = Array.from({ length: historyLength }, (_, i) =>
    index.get(shift(ctx.day, i + 1 - historyLength)),
  );
  const first = shift(ctx.day, 1 - historyLength);
  const intro = panel(
    "iv-welcome",
    box("iv-detail", heading(longDate(ctx.day)), muted(description)),
    action,
  );
  if (current?.note) intro.classList.add("iv-note");
  const period = panel(
    "iv-period",
    box(
      "iv-detail",
      strong("Daily readings"),
      muted(longDate(first) + " – " + longDate(ctx.day) + " · Gaps mean no reading."),
    ),
    range,
  );
  const cards = box(
    "iv-measures",
    ...["sleep", "hr", "hrv"].map((k) => metricCard(list, k)),
    feelingCard(list),
  );
  const trends = comparison(ctx, list, index, first);
  stage.replaceChildren(
    intro,
    period,
    cards,
    ...(trends ? [trends] : []),
    checkinTable(ctx, list.filter(Boolean).reverse()),
  );
}

// Protocol shared by the phone export companions. Never infer schema or units
// from an unrelated file. Decode only a user-selected, bounded local CSV.
const formats = {
  workout: {
    header: "date,name,type,minutes,distance,distance_unit",
    label: "Workouts",
    title: "workout",
    glyph: "barbell",
    details:
      "Use strength, cardio, mobility, sport or other. Enter whole minutes and use km or mi for distance. Each row is a completed workout.",
  },
  recovery: {
    header: "date,sleep_minutes,resting_hr_bpm,hrv_ms,energy,stress",
    label: "Recovery",
    title: "check-in",
    glyph: "heart",
    details:
      "One row per day. Use minutes asleep, resting beats per minute and HRV in milliseconds. Energy and stress are ratings from 1 to 5. Leave unknown values blank.",
  },
};

function columns(line) {
  if (line.length > 2048 || /[\u0000-\u001f\u007f-\u009f]/u.test(line))
    throw Error("Use one plain row per line.");
  const result = [];
  let current = "",
    quoted = false,
    closed = false;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (quoted) {
      if (c !== '"') current += c;
      else if (line[i + 1] === '"') {
        current += '"';
        i++;
      } else {
        quoted = false;
        closed = true;
      }
    } else if (c === ",") {
      result.push(current.trim());
      current = "";
      closed = false;
    } else if (!current && !closed && c === '"') quoted = true;
    else if (closed || c === '"') throw Error("Check the quotation marks.");
    else current += c;
  }
  if (quoted) throw Error("Close the quoted field.");
  result.push(current.trim());
  if (result.length !== 6) throw Error("Use exactly six columns, including empty fields.");
  return result;
}

function csvNumber(text, label, limit, decimal = false) {
  const accepted = decimal ? /^[0-9]+(?:\.[0-9]+)?$/ : /^[0-9]+$/;
  if (!accepted.test(text) || text.length > 24 || Number(text) > limit) {
    throw Error(
      label + " must be " + (decimal ? "a number" : "a whole number") + " from 0 to " + limit + ".",
    );
  }
  return Number(text);
}

function convert(kind, fields) {
  const [day] = fields;
  if (!validDay(day) || day > today()) throw Error("Use YYYY-MM-DD for today or a past date.");
  if (kind === "recovery") {
    const entry = { kind, day, note: "" };
    keys.forEach((key, i) => {
      const measure = measures[key];
      entry[key] = csvNumber(fields[i + 1] || "0", measure.name, measure.limit);
    });
    if (!keys.some((k) => entry[k])) throw Error("Enter at least one reading or rating.");
    return entry;
  }
  const [, name, type, time, amount, unit] = fields;
  if (!name || name.length > 180 || /[<>]/u.test(name) || /^[=+@-]/u.test(name)) {
    throw Error("Use a plain workout name, up to 180 characters.");
  }
  if (!types.includes(type)) throw Error("Choose strength, cardio, mobility, sport or other.");
  const minutes = csvNumber(time, "Minutes", 1440);
  const distanceValue = csvNumber(amount || "0", "Distance", 10000, true);
  if ((unit || distanceValue) && !["km", "mi"].includes(unit)) throw Error("Give distance in km or mi.");
  return {
    kind,
    day,
    name,
    type,
    minutes,
    distance: distanceValue,
    distanceUnit: unit || "km",
    done: true,
    sets: 0,
    reps: 0,
    weight: 0,
    weightUnit: "kg",
    muscle: "",
    note: "",
  };
}

async function readCsv(kind, file) {
  if (!/\.csv$/i.test(file.name) || !file.size || file.size > 128 * 1024)
    throw Error("Choose a nonempty CSV file up to 128 KiB.");
  let text;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
  } catch {
    throw Error("Choose a readable UTF-8 CSV file.");
  }
  const lines = text.replaceAll("\r\n", "\n").replace(/\n$/, "").split("\n");
  if (lines.length < 2 || lines.length > 65) throw Error("Include one header and 1–64 data rows.");
  if (columns(lines[0]).join(",") !== formats[kind].header)
    throw Error("Use the exact column names and order from this template.");
  return lines.slice(1).map((line, i) => {
    try {
      return convert(kind, columns(line));
    } catch (error) {
      throw Error("Row " + (i + 2) + " — " + error.message);
    }
  });
}

function fingerprint(entry) {
  if (entry.kind === "recovery") return entry.day;
  const name = entry.name.toLowerCase().normalize("NFC").replace(/\s+/g, " ").trim();
  return JSON.stringify([entry.day, name, entry.type, entry.minutes, Math.round(km(entry) * 100)]);
}

// A completed session with the same numbers but another name or type was
// probably edited after an earlier import. Rows with their own exact match
// already account for theirs.
function lookalike(row, existing, claimed) {
  if (row.kind === "recovery" || !(row.minutes || row.distance)) return null;
  const [day, name, type, ...numbers] = JSON.parse(fingerprint(row));
  return existing.find((entry) => {
    const key = fingerprint(entry);
    const [otherDay, otherName, otherType, ...otherNumbers] = JSON.parse(key);
    return (
      !claimed.has(key) &&
      day === otherDay &&
      (name === otherName || type === otherType) &&
      numbers.join() === otherNumbers.join()
    );
  });
}

async function duplicates(ctx, rows) {
  const dates = rows.map((r) => r.day).sort();
  const start = dates[0],
    end = dates.at(-1);
  if (end > shift(start, 369)) throw Error("Keep the file within a 370-day period.");
  const existing = await ctx.api("planner", { start, end, anchor: ctx.day });
  const saved = existing.entries.filter(
    (e) => e.kind === rows[0].kind && (e.kind === "recovery" || e.done),
  );
  const seen = new Set(saved.map(fingerprint));
  const claimed = new Set(rows.map(fingerprint));
  return rows.map((r) => {
    const key = fingerprint(r);
    if (seen.has(key)) return { same: true };
    seen.add(key);
    return { same: false, similar: lookalike(r, saved, claimed) };
  });
}

function previewLine(r) {
  if (r.kind === "recovery") {
    return keys
      .filter((k) => r[k])
      .map((k) => measures[k].name + " " + reading(r, k))
      .join(" · ");
  }
  return [
    capitalize(r.type),
    duration(r.minutes),
    r.distance ? fmt(r.distance) + " " + r.distanceUnit : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

async function review(ctx, kind, rows, source) {
  const found = await duplicates(ctx, rows);
  if (!source.isConnected) return;
  const dupe = found.map((match) => match.same);
  const skipped = dupe.filter(Boolean).length;
  const format = formats[kind];
  const list = box("iv-preview");
  const summary = hint();
  const checkboxes = [];
  const selected = () => rows.filter((_, i) => checkboxes[i].checked && !dupe[i]);
  let saving = false;
  function sync() {
    const n = selected().length;
    commit.disabled = saving || !n;
    commit.textContent = "Import " + count(n, format.title);
    summary.textContent = n + " selected · " + skipped + " skipped as possible duplicates";
  }
  const commit = commitButton("", null, async () => {
    const items = selected();
    if (!items.length || saving) return;
    saving = true;
    checkboxes.forEach((check) => (check.disabled = true));
    try {
      const check = await duplicates(ctx, items);
      if (!commit.closest("dialog[open]")) return;
      if (check.some((match) => match.same))
        throw Error("A matching record was added. Close this review and select the file again.");
      await ctx.save(items);
      if (!commit.closest("dialog[open]")) return;
      tab = kind === "recovery" ? "recovery" : "activity";
      await ctx.navigate(
        items
          .map((entry) => entry.day)
          .sort()
          .at(-1),
      );
      if (!commit.closest("dialog[open]")) return;
      closeModal();
      toast("Imported " + count(items.length, format.title) + " to this device.");
    } finally {
      saving = false;
      checkboxes.forEach((check, i) => (check.disabled = dupe[i]));
    }
  });
  rows.forEach((entry, i) => {
    const check = input("", "", "checkbox");
    const { similar } = found[i];
    check.checked = !dupe[i] && !similar;
    check.disabled = dupe[i];
    check.onchange = sync;
    checkboxes.push(check);
    const info = box(
      "iv-detail",
      strong(entry.name || longDate(entry.day)),
      hint((entry.name ? longDate(entry.day) + " · " : "") + previewLine(entry)),
      similar
        ? hint(
            "You may already have this as “" +
              similar.name +
              "”. Select it only if it was a separate session.",
          )
        : null,
    );
    const line = make("label", "iv-preview-row", check, info);
    if (dupe[i]) line.append(make("span", "chip", "Skipped"));
    list.append(line);
  });
  sync();
  const description =
    kind === "recovery"
      ? "Existing check-ins take priority. You can edit them in Recovery."
      : "Matching completed workouts are skipped. Possible matches start unselected. Planned workouts stay unchanged.";
  modal(
    "Review " + format.label.toLowerCase(),
    stack(para(description), summary, list),
    [btn("Cancel", null, closeModal), commit],
    "wide",
  );
}

function importCard(ctx, kind) {
  const format = formats[kind];
  const picker = input("", "", "file");
  picker.id = "insights-file-" + kind;
  picker.accept = ".csv,text/csv";
  picker.hidden = true;
  const browse = btn("Choose CSV", "file", () => picker.click(), "secondary");
  browse.setAttribute("aria-label", "Choose " + format.label.toLowerCase() + " CSV");
  picker.onchange = async () => {
    const file = picker.files?.[0];
    picker.value = "";
    if (!file || browse.disabled) return;
    browse.disabled = true;
    try {
      const rows = await readCsv(kind, file);
      if (picker.isConnected) await review(ctx, kind, rows, picker);
    } catch (e) {
      if (picker.isConnected) problem(e);
    } finally {
      browse.disabled = false;
    }
  };
  const header = make("code", "iv-header", format.header);
  const copy = btn(
    "Copy header",
    "copy",
    async () => {
      try {
        await navigator.clipboard.writeText(format.header);
        toast("CSV header copied.");
      } catch {
        const selection = document.getSelection();
        selection.selectAllChildren(header);
        toast("Header selected. Use your keyboard to copy it.");
      }
    },
    "iv-inline",
  );
  return panel(
    "iv-source-card",
    box("iv-source-title", icon(format.glyph, 20), heading(format.label)),
    muted(format.details),
    spacer(),
    header,
    box("iv-actions", copy, spacer(), picker, browse),
  );
}

function sources(ctx, stage) {
  const intro = panel(
    "iv-welcome",
    box(
      "iv-detail",
      heading("Apple Health & Health Connect"),
      muted(
        "Choose an encrypted phone transfer or a CSV. Files are reviewed locally, with no account connection or automatic sync.",
      ),
    ),
    icon("shield", 23),
  );
  const guide = panel(
    "iv-guide",
    heading("CSV requirements"),
    box(
      "iv-detail",
      strong("One header, up to 64 entries"),
      muted(
        "Choose a UTF-8 CSV up to 128 KiB. Use the column names and order above. Enclose names containing commas in double quotes.",
      ),
    ),
    box(
      "iv-detail",
      strong("Local calendar dates"),
      muted(
        "Use YYYY-MM-DD for today or earlier. A file can span up to 370 days. For two similar workouts, include their start times in their names.",
      ),
    ),
    box(
      "iv-detail",
      strong("Review before saving"),
      muted(
        "Aether skips matching workouts and days with existing recovery check-ins. Choosing a file alone saves nothing. Your original file stays where you put it.",
      ),
    ),
  );
  const transfer = transferPanel(ctx, async ({ kind, day }) => {
    tab = kind === "recovery" ? "recovery" : "activity";
    await ctx.navigate(day);
  });
  stage.append(
    intro,
    transfer,
    box("iv-sources", importCard(ctx, "workout"), importCard(ctx, "recovery")),
    guide,
  );
}

export async function renderInsights(ctx) {
  if (ctx.root.hidden) return;
  const tabs = group(menu, tab, (value) => choose(ctx, value));
  tabs.setAttribute("aria-label", "Insights views");
  const controls = tab === "activity" ? yearControl(ctx) : tab === "recovery" ? dateStepper(ctx) : null;
  const stage = box("iv-stage");
  stage.dataset.view = tab;
  ctx.root.replaceChildren(box("page stack iv-page", box("iv-tools", tabs, controls), stage));
  if (tab === "recovery") recovery(ctx, stage);
  else if (tab === "sources") sources(ctx, stage);
  else {
    try {
      await activity(ctx, stage);
    } catch (error) {
      if (!stage.isConnected) return;
      stage.replaceChildren(
        panel(
          "iv-welcome",
          muted(error.message),
          btn("Retry", "refresh", () => renderInsights(ctx)),
        ),
      );
    }
  }
}

export function showActivity() {
  tab = "activity";
}

export function showRecovery() {
  tab = "recovery";
}
