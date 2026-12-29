import assert from "node:assert/strict";
import test from "node:test";
import {
  briefingPrompt,
  conflictGroups,
  elapsedSleep,
  nextSlot,
  progressionSteps,
  windowStats,
} from "../aether/ui/daily-plan.js";

const slot = (time, end = "", day = "2024-02-29") => ({ day, time, end, name: "Session" });

test("connected calendar overlaps include nested events, excluding adjacent dates and completed tasks", () => {
  const a = slot("09:00", "10:00");
  const b = slot("09:01", "09:30");
  const c = slot("09:59", "11:00");
  const d = slot("10:30");
  const other = [slot("11:00"), slot("09:00", "", "2024-03-01"), slot(""), { ...a, done: true }];
  const groups = conflictGroups([b, c, d, a, ...other]);
  assert.equal(groups.length, 1);
  assert.deepEqual(groups[0].events, [a, b, c, d]);
});

test("calendar start-only tasks hold one minute and preserve a missing end in a move draft", () => {
  const a = { ...slot("10:00"), id: "a" };
  const b = slot("10:00");
  assert.equal(conflictGroups([a, b]).length, 1);
  assert.deepEqual(nextSlot(a, [a, b]), { time: "10:01", end: "" });
  assert.equal(nextSlot(a, [{ ...a }]), null);
  assert.equal(nextSlot(slot("23:59"), [slot("23:59")]), null);
});

test("slot draft skips later busy periods and cannot propose invalid end times", () => {
  const a = slot("09:00", "10:00");
  const b = slot("09:59", "10:20");
  const c = slot("11:10", "11:30");
  const d = slot("12:30", "13:00");
  assert.deepEqual(nextSlot(a, [d, b, c]), { time: "11:30", end: "12:30" });
  assert.equal(nextSlot(slot("21:30", "22:30"), [slot("21:00", "23:00")]), null);
});

test("briefing excludes extra data and requires explicit inclusion of calendar titles", () => {
  const event = { ...slot("09:00"), name: "Sensitive title", note: "Never include notes", sleep: 333 };
  const anonymous = briefingPrompt(event.day, [event]);
  assert.ok(anonymous.includes("09:00"));
  assert.doesNotMatch(anonymous, /Sensitive title|Never include|333/);
  const titled = briefingPrompt(
    event.day,
    Array.from({ length: 41 }, () => event),
    true,
  );
  assert.equal(titled.split("Sensitive title").length, 41);
  assert.doesNotMatch(titled, /Never include|333/);
});

test("sleep duration supports overnight and daytime windows with awake time", () => {
  assert.equal(elapsedSleep("22:45", "06:30", 15), 450);
  assert.equal(elapsedSleep("10:45", "11:45", 0), 60);
  for (const args of [
    ["", "07:00", 0],
    ["23:00", "23:00", 0],
    ["24:00", "07:00", 0],
    ["22:45", "22:55", 10],
    ["22:45", "22:55", -1],
    ["22:45", "22:55", 0.5],
  ])
    assert.throws(() => elapsedSleep(...args));
});

test("recovery windows count positive readings per metric without treating gaps as zeros", () => {
  const rows = [{ sleep: 420 }, undefined, { hr: 60, sleep: 0 }, { sleep: 480 }];
  assert.deepEqual(windowStats(rows, "sleep"), { count: 2, average: 450, low: 420, high: 480 });
  assert.deepEqual(windowStats(rows, "hrv"), { count: 0, average: null });
});

const base = {
  kind: "workout",
  id: "old",
  day: "2024-02-21",
  done: true,
  note: "Do not copy",
  weight: 50,
  weightUnit: "kg",
  reps: 8,
  minutes: 0,
};
test("progression is cumulative, accepts decreases and produces independent editable plans", () => {
  const plan = progressionSteps(base, "weight", "2024-02-29", 3, -2.5);
  assert.deepEqual(
    plan.map((row) => row.day),
    ["2024-02-29", "2024-03-07", "2024-03-14"],
  );
  assert.deepEqual(
    plan.map((row) => row.weight),
    [47.5, 45, 42.5],
  );
  assert.ok(
    plan.every(
      (row) => !row.id && !row.done && row.note === "" && row.weightUnit === "kg" && row.reps === 8,
    ),
  );
  assert.equal(base.weight, 50);
  assert.equal(base.note, "Do not copy");
});
test("invalid plans are rejected as a whole before any save", () => {
  for (const [key, count, change] of [
    ["reps", 2, 0.5],
    ["reps", 2, -4],
    ["minutes", 1, 2],
    ["weight", 9, 1],
    ["weight", 2, 9999],
    ["weight", 3, NaN],
    ["note", 2, 1],
  ])
    assert.throws(() => progressionSteps(base, key, "2024-02-29", count, change));
  assert.throws(() => progressionSteps(base, "weight", "2024-02-21", 2, 1));
  assert.throws(() => progressionSteps(base, "weight", "9998-12-25", 2, 1));
});
