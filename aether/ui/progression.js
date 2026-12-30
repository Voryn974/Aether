// Only logged measurements can seed a progression. The user supplies all
// changes and reviews the resulting independent plans before anything is saved.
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
  numberField,
  options,
  select,
  stack,
  toast,
} from "./kit.js";
import { pretty, shift, today, validDay } from "./dates.js";
import { progressionSteps } from "./daily-plan.js";

const labels = {
  weight: "Weight",
  sets: "Sets",
  reps: "Reps per set",
  minutes: "Minutes",
  distance: "Distance",
};
const formatDay = (day) =>
  pretty(day, { weekday: "short", month: "short", day: "numeric", year: "numeric" });
const nextDate = (day) => (day > today() ? day : today());
const keys = (item) => Object.keys(labels).filter((key) => item[key] > 0);
const nameKey = (item) => item.name.trim().toLowerCase();

export function progressionAction(ctx, records, metrics) {
  const eligible = records.filter((entry) => entry.done && keys(entry).length);
  const button = btn("Plan progression", "trend", () => builder(ctx, eligible, metrics));
  button.disabled = !eligible.length;
  if (button.disabled) button.title = "Log a completed exercise with at least one measurement first.";
  return button;
}

function builder(ctx, records, metrics) {
  const exercise = select(
    records.map((item) => [item.id, [item.name, formatDay(item.day), metrics(item)].join(" · ")]),
  );
  const measure = select([]);
  const date = Object.assign(input("", "", "date"), { max: "9998-12-31", required: true });
  const sessions = numberField(4, 1, 8);
  const change = numberField(0, -10000, 10000);
  const copy = hint();
  const instructions = hint();
  const preview = box("progression-preview");
  preview.setAttribute("aria-live", "polite");
  const pick = () => records.find((entry) => entry.id === exercise.value);
  const unit = (key) =>
    key === "weight" ? pick().weightUnit : key === "distance" ? pick().distanceUnit : "";
  function planned() {
    if (
      ![date, sessions, change].every((el) => el.validity.valid) ||
      !validDay(date.value) ||
      date.value < today()
    )
      throw Error("Choose a valid start date, weekly change and 1–8 sessions.");
    return progressionSteps(
      pick(),
      measure.value,
      date.value,
      sessions.valueAsNumber,
      change.valueAsNumber,
    );
  }
  const save = commitButton("Save plan", "check", async () => {
    const entries = planned();
    const controls = [exercise, measure, date, sessions, change];
    controls.forEach((control) => (control.disabled = true));
    try {
      await submit(entries);
    } finally {
      controls.forEach((control) => (control.disabled = false));
    }
  });
  async function submit(entries) {
    const start = entries[0].day;
    const end = entries.at(-1).day;
    // A plan can extend far beyond this view's cached date range. Check
    // existing entries on those dates before creating any additional rows.
    const snapshot = await ctx.api("planner", { start, end, anchor: start });
    if (!save.closest("dialog[open]")) return;
    if (JSON.stringify(entries) !== JSON.stringify(planned()))
      return toast("Your choices changed during review. Check the preview and try again.");
    const dates = new Set(entries.map((entry) => entry.day));
    const duplicate = snapshot.entries.find(
      (item) => item.kind === "workout" && dates.has(item.day) && nameKey(item) === nameKey(entries[0]),
    );
    if (duplicate)
      return toast(
        "Already on the calendar for " + formatDay(duplicate.day) + ". Choose a different plan.",
      );
    await ctx.save(entries);
    if (!save.closest("dialog[open]")) return;
    closeModal();
    // Confirm before moving the calendar. A late message would replace a warning
    // in an editor opened during the move.
    toast("Planned " + entries.length + (entries.length === 1 ? " session." : " weekly sessions."));
    if (ctx.active() === "workouts") await ctx.navigate(start);
  }
  function draw() {
    preview.replaceChildren();
    try {
      const key = measure.value;
      for (const entry of planned()) {
        const target = [labels[key], entry[key], unit(key)].filter(Boolean).join(" ");
        preview.append(box("progression-step", hint(formatDay(entry.day)), make("strong", "", target)));
      }
      save.disabled = false;
    } catch (error) {
      preview.append(hint(error.message));
      save.disabled = true;
    }
  }
  function chooseMetric() {
    const key = measure.value;
    change.step = ["weight", "distance"].includes(key) ? "0.0001" : "1";
    change.value = 0;
    instructions.textContent = [
      "Starting",
      labels[key].toLowerCase(),
      "·",
      pick()[key],
      unit(key),
      "· Your change applies to the first session and each week after. Enter a negative amount to decrease.",
    ]
      .filter(Boolean)
      .join(" ");
    draw();
  }
  function chooseExercise() {
    const base = pick();
    options(
      measure,
      keys(base).map((key) => [key, [labels[key], unit(key)].filter(Boolean).join(" · ")]),
    );
    date.min = nextDate(shift(base.day, 1));
    date.value = nextDate(shift(base.day, 7));
    copy.textContent = base.name + " · " + metrics(base);
    chooseMetric();
  }
  exercise.onchange = chooseExercise;
  measure.onchange = chooseMetric;
  for (const control of [date, sessions, change]) control.oninput = control.onchange = draw;
  chooseExercise();
  modal(
    "Plan progression",
    stack(
      field("Completed exercise · last 28 days", exercise),
      copy,
      box("pair", field("Measurement", measure), field("Weekly change", change)),
      instructions,
      box("pair", field("First session", date), field("Weekly sessions", sessions)),
      heading("Planned sessions"),
      preview,
      hint(
        "These are your targets. Other measurements stay fixed. Notes and completion status are excluded.",
      ),
    ),
    [btn("Cancel", null, closeModal), save],
    "wide progression-editor",
  );
}

// The chart's own computations normalize weight and distance, select qualifying
// sets and pair times with distances. Reuse them for a comparable previous window.
export function progressComparison(label, points, prior, display, specific) {
  const measured = points.filter((point) => point.value > 0);
  const recent = measured.at(-1);
  const previous = measured.at(-2);
  const text = [];
  if (specific && recent) {
    const short = (point) => pretty(point.day, { month: "short", day: "numeric" });
    text.push(short(recent) + " · " + display(recent.value));
    if (previous) {
      text.push(short(previous) + " · " + display(previous.value));
      const delta = recent.value - previous.value;
      const movement =
        label === "Pace" ? (delta < 0 ? " faster" : " slower") : delta < 0 ? " less" : " more";
      text.push(
        display(recent.value) === display(previous.value)
          ? "Same at displayed precision"
          : display(Math.abs(delta)) + movement,
      );
    } else text.push("One measured day");
  }
  return box(
    "progression-compare",
    make("strong", "", label + " · prior 28 days"),
    make("span", "", prior > 0 ? display(prior) : "No measurement"),
    text.length
      ? hint("Recent days · " + text.join(" · "))
      : hint("Pick an exercise to compare recent days."),
  );
}
