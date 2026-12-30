import assert from "node:assert/strict";
import test from "node:test";
import { answerSource, chatModels, replySummary, sourceLabel } from "../aether/ui/chat-models.js";

test("Status announcements report outcomes without quoting a prompt, error or response", () => {
  assert.equal(replySummary(1, 0, 0), "Reply ready.");
  assert.equal(replySummary(1, 1, 0), "Reply failed.");
  assert.equal(replySummary(1, 0, 1), "Reply stopped.");
  assert.equal(replySummary(1, 0, 0, 1), "Reply cut off at the length limit.");
  assert.equal(replySummary(2, 0, 0, 1), "2 of 2 replies ready. 1 cut off at the length limit.");
  assert.equal(replySummary(2, 0, 0), "2 of 2 replies ready.");
  assert.equal(replySummary(3, 1, 1), "1 of 3 replies ready. 1 failed. 1 stopped.");
});

const target = { provider: "llama", model: "aether-local", identity: "first-file" };
const runtime = { name: "llama.cpp", local: true };
const first = answerSource(target, runtime, "Qwen.gguf");
const second = answerSource({ ...target, identity: "second-file" }, runtime, "Mistral.gguf");
const answer = (source, text = "Done") => ({ source, text });

test("A selection, draft, failed request and uncommitted stream never count as an answer", () => {
  assert.deepEqual(chatModels([]), []);
  assert.deepEqual(
    chatModels([{ answers: [{ target }, { source: first }, answer(first, " "), answer(second, "")] }]),
    [],
  );
});

test("A model appears once in original prompt order, across repeated requests", () => {
  const result = chatModels([
    { answers: [answer(first), answer(second)] },
    { answers: [answer(second)] },
    { answers: [answer(first)] },
  ]);
  assert.deepEqual(result, [
    { ...first, replies: 2 },
    { ...second, replies: 2 },
  ]);
  assert.equal(sourceLabel(result[0]), "llama.cpp · Qwen.gguf · Local");
  assert.deepEqual(first, answerSource(target, runtime, "Qwen.gguf"));
});

test("Identical IDs from different providers stay distinct, even after a model switch", () => {
  const chosen = { provider: "openai", model: "example" };
  const source = answerSource(chosen, { name: "OpenAI", local: false }, chosen.model);
  chosen.provider = "ollama";
  const other = answerSource(chosen, { name: "Ollama", local: true }, chosen.model);
  chosen.model = "different";
  const used = chatModels([{ answers: [answer(source), answer(other)] }]);
  assert.deepEqual(used.map(sourceLabel), ["OpenAI · example · Cloud", "Ollama · example · Local"]);
});
