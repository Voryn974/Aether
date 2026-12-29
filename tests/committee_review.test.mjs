import assert from "node:assert/strict";
import test from "node:test";
import { cloudEstimate, microRate } from "../aether/ui/committee-cost.js";
import {
  citations,
  claimError,
  consensus,
  label,
  passages,
  rank,
  reviewContext,
} from "../aether/ui/committee-plan.js";

function answer(number, name, text) {
  return { number, key: "C" + number, m: { key: name, name }, include: true, text };
}
function fixture() {
  const a = answer(1, "Mistral", "The river is rising. Check the gauge.");
  const b = answer(2, "Qwen", "Levels are falling.");
  const c = answer(3, "Mistral", "Readings fluctuate. The forecast is uncertain.");
  const links = new Map([
    [a.key, { stance: "supports", quote: "The river is rising." }],
    [b.key, { stance: "challenges", quote: b.text }],
  ]);
  const claim = {
    text: "Water is rising",
    origin: a.key,
    links,
    verdict: "unverified",
    location: "",
    excerpt: "",
  };
  return {
    a,
    b,
    c,
    claim,
    weights: new Map([
      [a.m.key, 3],
      [b.m.key, 2],
    ]),
  };
}

test("labels, ranking and ties use shuffled numbers, independent of member order", () => {
  const { a, b, c, weights } = fixture();
  const ratings = new Map([
    [a.key, { score: 2 }],
    [b.key, { score: 3 }],
    [c.key, { score: 1 }],
  ]);
  const rows = rank([b, a, c], ratings, weights);
  assert.deepEqual(
    rows.map((r) => [r.place, label(r.card, true), r.points]),
    [
      [1, "Response 1", 6],
      [1, "Response 2", 6],
      [3, "Response 3", 3],
    ],
  );
  assert.equal(label(rows[1].card, false), "Response 2 · Qwen");
  b.include = false;
  ratings.delete(c.key);
  assert.deepEqual(
    rank([b, a, c], ratings, weights).map((row) => row.card.number),
    [1],
  );
});

test("a reader's claim needs an exact passage and source checks need provenance", () => {
  const { a, b, claim } = fixture();
  assert.equal(claimError(claim, [a, b]), "");
  assert.match(claimError({ ...claim, links: new Map() }, [a, b]), /at least one/);
  assert.match(claimError({ ...claim, verdict: "supports" }, [a, b]), /both/);
  assert.match(claimError({ ...claim, verdict: "verified by AI" }, [a, b]), /status/);
  const cited = {
    ...claim,
    verdict: "challenges",
    location: "River survey, fig. 4",
    excerpt: "Trend reversing",
  };
  assert.equal(claimError(cited, [a, b]), "");
  claim.links.get(b.key).quote = "Levels are rising.";
  assert.match(claimError(claim, [a, b]), /Response 2/);
});

test("weighted disagreement is preserved and a later answer never doubles a vote", () => {
  const { a, b, c, claim, weights } = fixture();
  const split = consensus(claim, [a, b], weights);
  assert.equal(split.status, "Disagreement");
  assert.deepEqual(split.totals, { supports: 3, challenges: 2, unclear: 0, unmarked: 0 });
  const update = consensus(claim, [c, b, a], weights);
  assert.equal(update.votes.length, 2);
  assert.equal(update.totals.unmarked, 3);
  assert.equal(update.status, "Partial view");
  claim.links.set(c.key, { stance: "challenges", quote: c.text });
  const resolved = consensus(claim, [a, b, c], weights);
  assert.equal(resolved.status, "Consensus against");
  assert.equal(resolved.total, 5);
  assert.equal(resolved.totals.challenges, 5);
  assert.equal(claim.verdict, "unverified");
  b.include = false;
  assert.equal(consensus(claim, [a, b, c], weights).status, "Partial view");
});

test("quoting a passage does not assert a position", () => {
  const { a, b, claim, weights } = fixture();
  claim.links.get(b.key).stance = "reference";
  assert.equal(consensus(claim, [a, b], weights).status, "Partial view");
  claim.links.get(a.key).stance = "unclear";
  assert.equal(consensus(claim, [a, b], weights).status, "Unresolved");
  claim.links.get(a.key).stance = "supports";
  claim.links.get(b.key).stance = "supports";
  assert.equal(consensus(claim, [a, b], weights).status, "Consensus for");
});

test("follow-up material omits notes, excluded quotes, excluded claim origins and model names", () => {
  const { a, b, claim, weights } = fixture();
  const ratings = new Map([
    [a.key, { score: 5, note: "Do not send this" }],
    [b.key, { score: 2 }],
  ]);
  const context = () => reviewContext([a, b], [claim], ratings, weights);
  const full = context();
  assert.match(full, /Reader check: Unverified/);
  assert.match(full, /Disagreement/);
  assert.match(full, /Response 1: 5 × 3/);
  assert.doesNotMatch(full, /Do not send|Mistral|Qwen/);
  claim.excerpt = "Field observation A";
  claim.location = "Summary p. 8";
  claim.verdict = "inconclusive";
  b.include = false;
  assert.match(context(), /Field observation A/);
  assert.doesNotMatch(context(), /Levels are falling|Response 2/);
  b.include = true;
  a.include = false;
  assert.doesNotMatch(context(), /Field observation A|Water is rising|Response 1/);
  b.include = false;
  assert.equal(context(), "");
});

test("passage suggestions are bounded exact substrings and citations are inert suggestions", () => {
  const text =
    "First sentence. Second sentence!\nThird line.\n" + "x".repeat(499) + "🌷" + "x".repeat(300);
  const choices = passages(text);
  assert.deepEqual(choices.slice(0, 3), ["First sentence.", "Second sentence!", "Third line."]);
  assert.ok(choices.every((s) => s.length <= 500 && text.includes(s) && s.isWellFormed()));
  assert.equal(passages(Array.from({ length: 90 }, (_, i) => "Item " + i).join("\n")).length, 64);
  assert.deepEqual(
    citations(
      "https://example.org/a. https://example.org/a https://user@example.org/a file:///tmp/link javascript:omit",
    ),
    ["https://example.org/a"],
  );
});

test("live estimates use UTF-8 input, full output limits, one price per call and no local costs", () => {
  const members = ["first", "second", "unknown", "local"].map((model) => ({
    model,
    local: model === "local",
  }));
  const calls = members.map((member) => ({
    member: { ...member, perPrompt: "Original text" },
    prompt: "☀",
  }));
  const quote = cloudEstimate(calls, ({ model }) =>
    model === "unknown" ? null : model === "second" ? { input: 2, output: 6 } : { input: 1, output: 1 },
  );
  assert.equal(quote.unknown, 1);
  assert.deepEqual(
    quote.lines.map((l) => l.input),
    [1027, 1027, 1027],
  );
  assert.deepEqual(
    quote.lines.map((l) => l.cost),
    [5123n, 26630n, null],
  );
  assert.equal(quote.amount, 31753n);
  assert.ok(
    quote.lines.every(
      (line) => !Object.hasOwn(line, "prompt") && !Object.hasOwn(line.member, "perPrompt"),
    ),
  );
  const shorter = cloudEstimate([{ member: members[1], prompt: "x".repeat(100) }], () => ({
    input: 2,
    output: 6,
  }));
  assert.equal(shorter.amount, 26824n);
});

test("prices use exact decimal round-up, never round a nonzero estimate down to free", () => {
  assert.equal(microRate(1.000001), 1000001n);
  assert.equal(microRate(0.000249), 249n);
  assert.equal(microRate(0.00000001), 1n);
  assert.equal(microRate(1e6), 1000000000000n);
  for (const rate of [Infinity, -1, 1e7, NaN, 0, undefined]) assert.throws(() => microRate(rate));
  const estimate = cloudEstimate([{ member: { local: false }, prompt: "x" }], () => ({
    input: 0.0000001,
    output: 0.0000001,
  }));
  assert.equal(estimate.amount, 1n);
});
