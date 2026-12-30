// Run with node --test tests/schedule_parser.test.mjs (Node 22.7 or newer).
import test from "node:test";
import assert from "node:assert/strict";
import { parseEvents, parseEvent, relativeDate } from "../aether/ui/schedule-parser.js";
import { dueAt, wallClock } from "../aether/ui/dates.js";

const base = "2026-12-29"; // Tuesday
const quick = (text, day = base) =>
  parseEvents(text, day).map((item) => [item.name, item.day, item.time, item.end]);

test("the reviewed event has the same shape as manually entered tasks", () => {
  assert.deepEqual(parseEvent("Please remind me to call the dentist tomorrow at 10am", base), {
    kind: "event",
    name: "call the dentist",
    day: "2026-12-30",
    time: "10:00",
    end: "",
    done: false,
    note: "",
  });
});
test("multiple actions with separate times, including independent clauses", () => {
  assert.deepEqual(quick("Call a friend at 10am and go to gym at 3pm"), [
    ["Call a friend", base, "10:00", ""],
    ["go to gym", base, "15:00", ""],
  ]);
  assert.deepEqual(quick("Call at 6 p.m., gym at 8, and submit proposal at 9:30pm"), [
    ["Call", base, "18:00", ""],
    ["gym", base, "08:00", ""],
    ["submit proposal", base, "21:30", ""],
  ]);
  assert.deepEqual(quick("Visit the museum at noon, 4pm return books"), [
    ["Visit the museum", base, "12:00", ""],
    ["return books", base, "16:00", ""],
  ]);
});
test("dates carry forward but each relative term uses the selected day", () => {
  assert.deepEqual(quick("Pay rent tomorrow, then buy fruit; dinner in 3 days at 7pm"), [
    ["Pay rent", "2026-12-30", "", ""],
    ["buy fruit", "2026-12-30", "", ""],
    ["dinner", "2027-01-01", "19:00", ""],
  ]);
  assert.deepEqual(quick("Tomorrow, call at 3 then go out at 6pm and rest on Thursday"), [
    ["call", "2026-12-30", "03:00", ""],
    ["go out", "2026-12-30", "18:00", ""],
    ["rest", "2026-12-31", "", ""],
  ]);
  assert.deepEqual(quick("Submit today and check tomorrow"), [
    ["Submit", base, "", ""],
    ["check", "2026-12-30", "", ""],
  ]);
  assert.deepEqual(quick("Friday, review at 14:30 and file at 16:00"), [
    ["review", "2027-01-01", "14:30", ""],
    ["file", "2027-01-01", "16:00", ""],
  ]);
});
test("single relative anchors are safe to apply to a model suggestion", () => {
  assert.equal(relativeDate("walk tomorrow", base), "2026-12-30");
  assert.equal(relativeDate("Go the day after tomorrow", base), "2026-12-31");
  assert.equal(relativeDate("Call yesterday and today", base), "");
  assert.equal(relativeDate("Call tomorrow and on Friday", base), "");
  assert.equal(relativeDate("Next month", base), "");
});
test("relative weekdays and explicit dates cross month and year boundaries", () => {
  for (const [when, expected] of [
    ["today", base],
    ["yesterday", "2026-12-28"],
    ["in 4 days", "2027-01-02"],
    ["this Tuesday", base],
    ["next Tuesday", "2027-01-05"],
    ["last Tuesday", "2026-12-22"],
    ["on Friday", "2027-01-01"],
    ["on Thu", "2026-12-31"],
    ["on 2027-04-30", "2027-04-30"],
    ["March 15", "2027-03-15"],
    ["15th Mar", "2027-03-15"],
    ["March 15th, 2026", "2026-03-15"],
    ["on Friday, March 12, 2027", "2027-03-12"],
    ["Feb 29", "2028-02-29"],
  ])
    assert.deepEqual(quick("Lunch " + when + " at noon"), [["Lunch", expected, "12:00", ""]], when);
});
test("noon, midnight and short ranges", () => {
  for (const [when, start, end] of [
    ["at noon", "12:00", ""],
    ["at midnight", "00:00", ""],
    ["at 12am", "00:00", ""],
    ["at 12pm", "12:00", ""],
    ["tonight at 7", "19:00", ""],
    ["at 7 pm", "19:00", ""],
    ["at 7 p.m.", "19:00", ""],
    ["from 8 to 9:30", "08:00", "09:30"],
    ["11-1pm", "11:00", "13:00"],
    ["11am to 1", "11:00", "13:00"],
    ["3:15–5pm", "15:15", "17:00"],
    ["12-1 pm", "12:00", "13:00"],
    ["noon until 2:30pm", "12:00", "14:30"],
    ["from 9:30 a.m. to noon", "09:30", "12:00"],
    ["07:00—08:00", "07:00", "08:00"],
  ])
    assert.deepEqual(quick("Meeting " + when), [["Meeting", base, start, end]], when);
});
test("preserve unrelated numbers and conjunctions in titles", () => {
  for (const title of [
    "Review sections 1-3",
    "Buy milk and eggs",
    "Buy 2 tickets",
    "Collect 1/2 day pass",
    "Review version 12",
  ]) {
    assert.deepEqual(quick(title), [[title, base, "", ""]], title);
  }
  assert.deepEqual(quick("Pick up bread and milk at 8am"), [
    ["Pick up bread and milk", base, "08:00", ""],
  ]);
});
test("request a correction for impossible or conflicting inputs", () => {
  for (const invalid of [
    "Feb 30",
    "April 31",
    "on 2026-12-99",
    "on 15/04/2027",
    "Thursday 2027-01-01",
    "today tomorrow",
    "at 0pm",
    "at 13pm",
    "at 24:10",
    "at 12:72",
    "at 29",
    "at 9:5",
    "from 11pm to 1am",
    "at noon at 2pm",
  ]) {
    assert.throws(() => quick("Meet " + invalid), Error, invalid);
  }
});
test("civil dates have the same result across daylight saving changes", () => {
  assert.deepEqual(quick("Breakfast tomorrow at 8am", "2026-03-08"), [
    ["Breakfast", "2026-03-09", "08:00", ""],
  ]);
  assert.deepEqual(quick("Meet tomorrow at 10am", "2026-11-01"), [["Meet", "2026-11-02", "10:00", ""]]);
});
test("daily and weekly repeats start on the first matching day", () => {
  const repeats = (text, day = base) =>
    parseEvents(text, day).map((item) => [item.name, item.day, item.time, item.repeat]);
  for (const [text, expected] of [
    ["gym every monday at 6pm", ["gym", "2027-01-04", "18:00", 7]],
    ["gym at 6pm every Tuesday", ["gym", base, "18:00", 7]],
    ["Every Friday, lunch with Sam", ["lunch with Sam", "2027-01-01", "", 7]],
    ["remind me to take vitamins every day at 8am", ["take vitamins", base, "08:00", 1]],
    ["Every day, take vitamins", ["take vitamins", base, "", 1]],
    ["Water plants every week", ["Water plants", base, "", 7]],
    ["stretch every day starting tomorrow at 7am", ["stretch", "2026-12-30", "07:00", 1]],
    ["gym every thurs at 6pm", ["gym", "2026-12-31", "18:00", 7]],
    ["yoga every weds", ["yoga", "2026-12-30", "", 7]],
    ["run every day with Sam", ["run with Sam", base, "", 1]],
    ["book club every thursday to discuss novel", ["book club to discuss novel", "2026-12-31", "", 7]],
    ["gym every friday evening at 7pm", ["gym evening", "2027-01-01", "19:00", 7]],
    ["stretch every day before work", ["stretch before work", base, "", 1]],
    ["work from 8 until 9 every day", ["work", base, "08:00", 1]],
  ])
    assert.deepEqual(repeats(text), [expected], text);
  // Dates carry forward as before. A repeat covers only the clause it opens.
  assert.deepEqual(repeats("gym every monday at 6pm; call Bob"), [
    ["gym", "2027-01-04", "18:00", 7],
    ["call Bob", "2027-01-04", "", undefined],
  ]);
  for (const text of [
    "every monday gym at 6pm and dinner at 8pm",
    "every monday, gym at 6pm, dinner at 8pm",
  ])
    assert.deepEqual(repeats(text), [
      ["gym", "2027-01-04", "18:00", 7],
      ["dinner", "2027-01-04", "20:00", 7],
    ]);
  assert.deepEqual(repeats("gym every monday at 6pm; pack for a week trip"), [
    ["gym", "2027-01-04", "18:00", 7],
    ["pack for a week trip", "2027-01-04", "", undefined],
  ]);
  assert.deepEqual(repeats("vitamins every day and gym at 6pm"), [
    ["vitamins", base, "", 1],
    ["gym", base, "18:00", undefined],
  ]);
});
test("repeats that cannot be saved ask for a correction", () => {
  for (const text of [
    "standup every weekday at 9am",
    "pay rent on the 1st of every month",
    "gym every monday and wednesday at 6pm",
    "gym every Mon, Wed and Fri",
    "clean every other Friday",
    "call home every 2 weeks",
    "meditate every morning at 7",
    "swim every monday until March 3",
    "swim every day for 2 weeks",
    "swim every day for twelve weeks",
    "swim every day for the next month",
    "swim every day until march",
    "gym every day except sunday",
    "gym every tues and thurs at 6pm",
    "gym every monday at 6pm and friday at 6pm",
    "gym at 6pm, every monday",
    "gym every alternate monday",
    "gym every last monday",
    "gym every five days",
    "gym every fortnight",
    "party every january 5",
    "every morning walk the dog",
    "gym every monday next week",
    "gym every monday in the next month",
    "report every week by friday",
    "report every week due friday",
    "plan every monday meeting",
  ])
    assert.throws(() => quick(text), /repeat/i, text);
  for (const title of [
    "Read every chapter",
    "Check each door",
    "Review every monthly report",
    "Plan each week goals",
    "Watch Every Day a Little Death",
    "Clean every weekend mess",
    "Call every second year student",
  ])
    assert.deepEqual(quick(title), [[title, base, "", ""]], title);
});

test("a request to be reminded sets a reminder at the start time", () => {
  const now = new Date("2026-12-29T23:50:20");
  const read = (text) =>
    parseEvents(text, base, now).map(({ name, day, time, repeat, remind }) =>
      [name, day, time, repeat ?? 0, remind],
    );
  for (const [text, ...expected] of [
    ["remind me to call mom tomorrow at 5pm", ["call mom", "2026-12-30", "17:00", 0, 0]],
    ["Please remind me at 5pm to call mom", ["call mom", base, "17:00", 0, 0]],
    ["remind me about the call at 3pm", ["the call", base, "15:00", 0, 0]],
    ["remind me every day at 8am to stretch", ["stretch", base, "08:00", 1, 0]],
    // A missing time is left for the review form to ask about.
    ["remind me to pay rent", ["pay rent", base, "", 0, 0]],
    [
      "remind me to call at 5pm and walk at 6pm; add gym at 7pm",
      ["call", base, "17:00", 0, 0],
      ["walk", base, "18:00", 0, 0],
      ["gym", base, "19:00", 0, undefined],
    ],
    // Relative times use the clock, cross midnight and round up.
    ["remind me in 20 minutes to check the oven", ["check the oven", "2026-12-30", "00:11", 0, 0]],
    ["remind me to stand up in an hour", ["stand up", "2026-12-30", "00:51", 0, 0]],
    ["remind me to stand up in half an hour", ["stand up", "2026-12-30", "00:21", 0, 0]],
    ["bake bread in 20 minutes at 3pm", ["bake bread in 20 minutes", base, "15:00", 0, undefined]],
  ])
    assert.deepEqual(read(text), expected, text);
  assert.throws(() => read("remind me to call in 20 minutes at 5pm"), /one time/);
  for (const [phrase, day, time] of [
    ["an hour and a half", "2026-12-30", "01:21"],
    ["one and a half hours", "2026-12-30", "01:21"],
    ["1.5 hours", "2026-12-30", "01:21"],
    ["1 hour 30 minutes", "2026-12-30", "01:21"],
    ["an hour and 15 minutes", "2026-12-30", "01:06"],
    ["two hours", "2026-12-30", "01:51"],
    ["forty-five mins", "2026-12-30", "00:36"],
  ]) {
    assert.deepEqual(read(`remind me in ${phrase} to stretch`), [["stretch", day, time, 0, 0]], phrase);
    assert.deepEqual(read(`remind me to stretch in ${phrase}`), [["stretch", day, time, 0, 0]], phrase);
  }
  for (const text of ["in a couple of hours", "in a few minutes", "in 30 seconds", "in 0 minutes"])
    assert.throws(() => read(`remind me ${text} to stretch`), /Check the time/, text);
  // Only a leading time moves behind the task. Other uses of “to” stay put.
  assert.deepEqual(read("remind me about the trip to Paris tomorrow at 5pm"), [
    ["the trip to Paris", "2026-12-30", "17:00", 0, 0],
  ]);
  assert.deepEqual(read("remind me that I need to call Bob at 5pm"), [
    ["I need to call Bob", base, "17:00", 0, 0],
  ]);
  assert.deepEqual(read("remind me in 3 days to call Bob"), [["call Bob", "2027-01-01", "", 0, 0]]);
  assert.deepEqual(read("remind me 10 minutes before my 3pm meeting"), [
    ["my meeting", base, "15:00", 0, 10],
  ]);
  assert.deepEqual(read("remind me the day before my trip tomorrow at 9am"), [
    ["my trip", "2026-12-30", "09:00", 0, 1440],
  ]);
  assert.throws(() => read("remind me 25 minutes before my 3pm meeting"), /Reminders can alert/);
  assert.throws(() => read("remind me to pack 1 day before my trip on friday"), /how early/);
});
test("reminder times follow the wall clock", () => {
  assert.equal(dueAt({ day: "2027-01-01", time: "00:05" }, 10), "2026-12-31T23:55");
  // The clocks change on this date in the United States.
  assert.equal(dueAt({ day: "2027-03-14", time: "09:00" }, 1440), "2027-03-13T09:00");
  assert.equal(wallClock(new Date(2027, 0, 3, 23, 50, 59)), "2027-01-03T23:50");
});
