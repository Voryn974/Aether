import assert from "node:assert/strict";
import test from "node:test";
import { approvedQuestion, earlierMessages } from "../aether/ui/chat-context.js";

const cloud = { provider: "openai", identity: "gpt-test" };
const other = { provider: "gemini", identity: "gemini-test" };
const device = { provider: "ollama", identity: "local-test" };
const answer = (target, text, approved) => ({ target, text, approved });
const turn = (prompt, ...answers) => ({ prompt, answers });
const contents = (items) => items.map((x) => x.content);

test("A cloud model only gets its own replies and the text approved for it", () => {
  const turns = [
    turn("Local question", answer(device, "Local answer")),
    turn("Call Sam", answer(cloud, "Cloud answer", "Call [Name]"), answer(device, "Private answer")),
    turn("Another provider", answer(other, "Other answer", "Another provider")),
  ];
  assert.deepEqual(earlierMessages(turns, cloud, { cloud: true }), [
    { role: "user", content: "Call [Name]" },
    { role: "assistant", content: "Cloud answer" },
  ]);
  assert.deepEqual(contents(earlierMessages(turns, device)), [
    "Local question",
    "Local answer",
    "Call Sam",
    "Private answer",
  ]);
});

test("Failed replies and reopened turns without an approved copy stay on the device", () => {
  const turns = [turn("Reopened", answer(cloud, "Saved")), turn("Failed", answer(cloud, undefined, "Failed"))];
  assert.deepEqual(earlierMessages(turns, cloud, { cloud: true }), []);
});

test("Earlier turns keep their order and stop at the turn and length limits", () => {
  const turns = Array.from({ length: 8 }, (_, i) => turn("Q" + i, answer(cloud, "A" + i, "Q" + i)));
  const items = contents(earlierMessages(turns, cloud, { cloud: true }));
  assert.equal(items.length, 12);
  assert.deepEqual([items[0], items.at(-1)], ["Q2", "A7"]);
  assert.deepEqual(contents(earlierMessages(turns, cloud, { cloud: true, limit: 9 })), ["Q6", "A6", "Q7", "A7"]);
});

test("An earlier message the local request cannot carry ends the history", () => {
  const long = "x".repeat(32769);
  for (const middle of [turn("Long answer", answer(device, long)), turn(long, answer(device, "Reply"))]) {
    const turns = [turn("Q1", answer(device, "A1")), middle, turn("Q3", answer(device, "A3"))];
    assert.deepEqual(contents(earlierMessages(turns, device, { limit: 126000 })), ["Q3", "A3"]);
  }
  const fits = [turn("Q", answer(device, long.slice(1)))];
  assert.equal(earlierMessages(fits, device).length, 2);
});

test("Only an edited review replaces the visible message", () => {
  const complete = "Rules\n\nCurrent request\n\nHello";
  assert.equal(approvedQuestion("Hello", complete, complete), "Hello");
  assert.equal(approvedQuestion("Hello", complete, "Hi"), "Hi");
});
