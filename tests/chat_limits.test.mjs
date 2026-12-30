import assert from "node:assert/strict";
import test from "node:test";
import { answerFor, historyRoom, limitLabel, promptLimit } from "../aether/ui/chat-limits.js";

test("prompt allowance follows the model that will answer", () => {
  const running = { limits: { prompt: 32768 } };
  assert.equal(promptLimit({ provider: "openai" }, running), 32768);
  assert.equal(promptLimit(undefined), 32768);
  assert.equal(promptLimit({ provider: "llama" }), 6000);
  assert.equal(promptLimit({ provider: "llama" }, running), 32768);
  // A temporary worker uses its own setting, not the running model's.
  assert.equal(promptLimit({ provider: "llama", promptLimit: 12000 }, running), 12000);
});

test("history uses the space beside the prompt", () => {
  assert.equal(historyRoom(undefined, 100), 3800);
  assert.equal(historyRoom(undefined, 5000), 1000);
  assert.equal(historyRoom({ characters: 48000 }, 100), 45800);
  assert.equal(historyRoom({ characters: 48000 }, 32000), 16000);
});

test("answer choices stay within the selected context", () => {
  const choice = { answers: [512, 1024] };
  assert.equal(answerFor(choice, 4096), 1024);
  assert.equal(answerFor(choice, 512), 512);
  assert.equal(limitLabel({ context: 4096, answer: 1024 }), "4,096 context · 1,024 answer tokens");
});
