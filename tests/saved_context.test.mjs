import assert from "node:assert/strict";
import test from "node:test";
import { approvedQuestion, earlierMessages } from "../aether/ui/chat-context.js";

// Saved chats load beside the page. Stand in for the few browser parts they touch.
const node = () =>
  new Proxy(function () {}, {
    get: (_, key) => (key === Symbol.toPrimitive ? () => "" : node()),
    set: () => true,
    apply: () => node(),
  });
globalThis.document = node();
globalThis.window = globalThis;
const records = [];
globalThis.fetch = async (_url, options) => {
  const body = JSON.parse(options?.body || "{}");
  if (body.turn) records.push(body);
  const data = body.options ? { options: { history: true } } : {};
  return { ok: true, status: 200, json: async () => data };
};
const { transcripts } = await import("../aether/ui/transcripts.js");

const question = "Call Sam";
const wrapped = "Rules\n\nCurrent request\n\nCall Sam";
const cases = {
  plain: [question, question],
  wrapped: [wrapped, wrapped],
  edited: [question, "Call [Name]"],
  wrappedEdited: [wrapped, wrapped.replace("Sam", "[Name]")],
  unwrapped: [wrapped, question],
};

test("Each saved reply repeats its question later only if it was approved as written", async () => {
  await transcripts.change({ history: true });
  const chat = { project: "" };
  const answers = Object.entries(cases).map(([identity, [reviewed, sent]]) => ({
    text: "Reply to " + identity,
    source: { provider: "openai", identity },
    approved: approvedQuestion(question, reviewed, sent),
  }));
  answers.push({ text: "Local reply", source: { provider: "ollama", identity: "local" } });
  transcripts.recorder(chat, question)(answers);
  await transcripts.flush();

  const [{ turn }] = records;
  assert.ok(!JSON.stringify(turn).includes("[Name]"));
  const reopened = transcripts.recover({ id: chat.id, project: "", turns: [turn] });
  const repeated = (identity) =>
    earlierMessages(reopened.turns, { provider: "openai", identity }, { cloud: true }).map((x) => x.content);
  for (const identity of ["plain", "wrapped", "unwrapped"])
    assert.deepEqual(repeated(identity), [question, "Reply to " + identity]);
  for (const identity of ["edited", "wrappedEdited"]) assert.deepEqual(repeated(identity), []);
  // Saves from before the flag, or with any other value, stay on the device.
  for (const unedited of [undefined, "yes", 1]) {
    const old = { ...turn, answers: turn.answers.map((answer) => ({ ...answer, unedited })) };
    const [first] = transcripts.recover({ id: chat.id, project: "", turns: [old] }).turns;
    assert.equal(first.answers[0].approved, undefined);
  }
});
