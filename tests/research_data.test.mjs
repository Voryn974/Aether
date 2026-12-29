// The research evidence and bounded context builder are independent of Qt.
import assert from "node:assert/strict";
import test from "node:test";
import {
  observations,
  late,
  evidenceText,
  followContext,
  responseRoom,
  rolePrompt,
  roleFacts,
  checkReadings,
} from "../aether/ui/research-data.js";

const time = Date.parse("2026-01-03T08:15:00Z");
const plan = {
  symbols: ["BTC", "ETH", "SOL"],
  threshold: 2,
  interval: "1h",
  demo: false,
  news: true,
  sentiment: true,
  question: "Check volume.",
};
const quote = (symbol, ratio, extra = {}) => ({
  symbol,
  pair: symbol + "-USD",
  interval: "1h",
  source: "Coinbase Exchange",
  synthetic: false,
  asOf: "2026-01-03T08:00:00Z",
  close: 130,
  changePct: -0.003,
  volumeRatio: ratio,
  stale: false,
  candles: Array.from({ length: 20 }, (_, n) => ({ low: 100 + n, high: 125 + n, close: 115 + n })),
  ...extra,
});
const example = {
  snapshots: [quote("ETH", 3.2), quote("BTC", 1.1)],
  errors: [{ symbol: "SOL", message: "Feed failed." }],
  warnings: [],
  sentiment: {
    source: "Alternative.me",
    value: 55,
    label: "Neutral",
    asOf: "2026-01-03T00:00:00Z",
    stale: false,
  },
};
const story = { date: "2026-01-02 04:00 UTC", title: "BTC volumes rise" };

test("accept only fresh approved assets and the requested source and interval", () => {
  const rows = [
    quote("ETH", 2),
    quote("BTC", 8, { synthetic: true }),
    quote("SOL", 4, { interval: "1d" }),
    quote("ADA", 17),
  ];
  const out = observations({ ...example, snapshots: rows }, plan, [], time);
  assert.deepEqual(
    out.snapshots.map((q) => q.symbol),
    ["ETH"],
  );
  const text = evidenceText(out, plan);
  assert.match(text, /Do not infer values for BTC, SOL/);
  assert.doesNotMatch(text, /ADA/);
  assert.match(text, /2× FLAG/);
});
test("never infer current prices from old, future, or cached bars", () => {
  for (const asOf of ["invalid", "2026-01-03T09:00:00Z", "2026-01-03T07:00:00Z"]) {
    assert.ok(late(quote("BTC", 2, { asOf }), time));
  }
  const out = observations(
    { ...example, snapshots: [quote("BTC", 3, { stale: true })] },
    plan,
    [],
    time,
  );
  assert.throws(() => evidenceText(out, plan), /No models/);
  assert.match(out.warnings.join(" "), /stale/);
});
test("volume order and time warnings are explicit, and each role sees the same limits", () => {
  const series = [quote("BTC", 1.4), quote("ETH", 3), quote("SOL", null)];
  const out = observations({ ...example, snapshots: series, errors: [] }, plan, [story], time);
  assert.deepEqual(
    out.snapshots.map((q) => q.symbol),
    ["ETH", "BTC", "SOL"],
  );
  assert.equal(series[0].symbol, "BTC");
  const packet = evidenceText(out, plan, { entry: 130, target: 144, stop: 100, ratio: 14 / 30 });
  assert.match(packet, /CoinDesk/);
  assert.match(packet, /predate/);
  assert.match(packet, /Crypto-wide Alternative\.me/);
  assert.match(packet, /volume unavailable/);
  assert.match(packet, /before costs/);
  assert.match(
    rolePrompt(["Chief", "", "", "Summarize"], plan, packet),
    /cannot be taken as financial advice/,
  );
});
test("practice and explicit exclusions keep external data out", () => {
  for (const options of [{ demo: true }, { demo: false, news: false, sentiment: false }]) {
    const config = { ...plan, ...options };
    const out = observations(
      { ...example, snapshots: [quote("ETH", 3, { synthetic: options.demo })] },
      config,
      [story],
      time,
    );
    assert.equal(out.sentiment, null);
    assert.equal(out.headlines.length, 0);
    assert.doesNotMatch(evidenceText(out, config), /BTC volumes rise|Alternative.me/);
    if (options.demo) assert.match(evidenceText(out, config), /SYNTHETIC/);
  }
});
test("handoff excerpts preserve limits, avoid broken Unicode and leave the question intact", () => {
  const names = ["Scout", "News", "Sentiment", "Charts", "Skeptic"];
  const base = "Style rules and question\n" + "A".repeat(5550);
  const make = responseRoom((s) => base + s, names, 6000);
  assert.ok(make);
  const prompt = make(names.map(() => ({ text: "🌙".repeat(500) })));
  assert.ok(prompt.length <= 6000 && prompt.startsWith(base) && prompt.isWellFormed());
  assert.ok(prompt.includes("Skeptic"));
  assert.equal(
    responseRoom((s) => "x".repeat(5980) + s, names, 6000),
    null,
  );
  assert.equal(
    responseRoom((s) => "x".repeat(6001) + s, [], 6000),
    null,
  );
});
test("a targeted follow-up recalls that specialist, skips failed rounds and bounds history", () => {
  const history = ["oldest", "earlier", "latest"].map((question) => ({
    plan: { ...plan, question },
    evidence: example,
    posts: [
      { role: "Skeptic", text: "review" },
      { role: "Chief", text: "summary" },
    ],
  }));
  history.push({ plan, posts: [] });
  const targeted = followContext(history, "Skeptic");
  assert.match(targeted, /earlier/);
  assert.match(targeted, /latest/);
  assert.match(targeted, /review/);
  assert.doesNotMatch(targeted, /oldest|summary/);
  assert.match(followContext(history), /summary/);
});

test("flag misattributed volume readings and exclude the conflicting answer from handoffs", async () => {
  const { checkVolumes, relay } = await import("../aether/ui/research-data.js");
  const rows = [quote("BTC", 0.8623341), quote("SOL", 2.030512), quote("ETH", 0.75129)];
  const text =
    "The volume multiple for SOL-USD is 2.030512×, while ETH-USD is 2.000000×, and BTC-USD is 0.8623341×.";
  const checks = checkVolumes(text, rows);
  assert.deepEqual(checks, ["ETH volume in the snapshot is 0.75129×."]);
  const conflict = { text, checks, role: "Chief" };
  assert.doesNotMatch(relay(conflict), /2\.000000/);
  const outgoing = responseRoom((s) => "Base" + s, ["Chief"], 6000)([conflict]);
  assert.match(outgoing, /withheld/);
  assert.doesNotMatch(outgoing, /2\.000000/);
  assert.doesNotMatch(followContext([{ plan, evidence: example, posts: [conflict] }]), /2\.000000/);
  assert.deepEqual(
    checkVolumes("BTC 0.86x volume. SOL-USD: 2.03×. ETH 2× threshold. BTC is below 2×.", rows),
    [],
  );
  assert.ok(checkVolumes("**SOL-USD** volume is 1.1x.", rows).length);
  assert.ok(checkVolumes("The SOL-USD hourly bar shows a volume multiple of 1.03×.", rows).length);
  assert.deepEqual(
    checkVolumes("The SOL-USD daily chart shows a volume multiple of 2.030512×.", rows),
    [],
  );
});

test("date headlines against the completed bar, including its open and excluding its close", () => {
  const warnings = (...timestamps) =>
    observations(
      example,
      plan,
      timestamps.map((date) => ({ ...story, date: "2026-01-03 " + date + " UTC" })),
      time,
    ).warnings.join(" ");
  for (const stamp of ["07:00", "07:05", "07:59"])
    assert.doesNotMatch(warnings(stamp), /predate|at or after|within the latest/);
  assert.match(warnings("06:59"), /predate/);
  for (const stamp of ["08:00", "08:10"]) assert.match(warnings(stamp), /at or after/);
  assert.match(warnings("06:10", "08:11"), /within the latest/);
});
test("the role's own task comes after the evidence and earlier contributions, within the budget", () => {
  const compose = (earlier) =>
    rolePrompt(["Sentiment", "", "", "Report the index"], plan, "Recorded values", earlier);
  const limit = compose("").length + 210;
  const actual = responseRoom(
    compose,
    ["Scout", "News"],
    limit,
  )([{ text: "A".repeat(480) }, { text: "B".repeat(480) }]);
  assert.equal(actual.length <= limit, true);
  assert.ok(actual.includes("News — B"));
  assert.ok(actual.indexOf("Report the index") > actual.indexOf("News — B"));
  assert.ok(actual.indexOf("Scout — A") > actual.indexOf("Recorded values"));
});

test("each speaker has a visible reading calculated without an AI response", () => {
  const titles = [
    { date: "2026-01-03 07:31 UTC", title: "Ethereum update" },
    { date: "2026-01-03 08:01 UTC", title: "New ETH figures" },
    story,
  ];
  const evidence = observations(example, plan, titles, time);
  const facts = roleFacts(evidence, plan, { entry: 130, target: 145, stop: 100, ratio: 0.5 });
  assert.match(facts.Scout, /ETH-USD volume is 3.2×/);
  assert.match(facts.News, /2 selected · 1 during/);
  assert.match(facts.Sentiment, /55\/100 · Neutral/);
  assert.match(facts.Charts, /Entry \$130 .* Stop \$100 .* Target \$145 .* 0.5 to 1/);
  assert.match(facts.Skeptic, /\$15 .* \$30/);
  assert.match(facts.Chief, /2 of 3.*2× · ETH/);
  const missing = roleFacts({ ...evidence, sentiment: null, headlines: [] }, plan, null);
  assert.match(missing.Charts, /do not support/);
  assert.match(missing.News, /No dated headlines/);
  assert.match(missing.Sentiment, /unavailable/);
});

test("some opposite sentiment readings, missing ranges and mistaken thresholds are isolated", () => {
  const sample = { ...example, sentiment: { ...example.sentiment, value: 12, label: "Extreme Fear" } };
  const check = (text) => checkReadings(text, sample, plan, { pair: "ETH-USD" });
  const conflict = check("The Fear & Greed score of 12/100 indicates an extremely low level of fear.");
  assert.equal(conflict.length, 1);
  assert.match(conflict[0], /Alternative.me reports 12\/100 \(Extreme Fear\)/);
  assert.equal(check("A low Fear and Greed score suggests a generally optimistic market.").length, 1);
  assert.equal(check("Fear & Greed is at 45 out of 100.").length, 1);
  assert.equal(check("No range was supplied for the paper exercise.").length, 1);
  assert.equal(check("The alert threshold of 1.75 is high.").length, 1);
  for (const sentence of [
    "Fear & Greed at 12/100 means extreme fear.",
    "The Fear & Greed score is not optimistic.",
    "The alert threshold of 2× is current.",
    "If the Fear & Greed index rose to 92/100 that would signal extreme greed.",
  ])
    assert.deepEqual(check(sentence), []);
  assert.deepEqual(checkReadings("No range was supplied.", example, plan, null), []);
});
