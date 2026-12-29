// Pure deterministic checks for the hypothetical range and its review binding.
import assert from "node:assert/strict";
import test from "node:test";
import { paperScenario, reviewableScenario } from "../aether/ui/scenario.js";

const end = Date.UTC(2025, 0, 1);
const now = end + 123000;

function quote({ interval = "1h", count = 25, source = "Coinbase Exchange" } = {}) {
  const step = interval === "1h" ? 3600 : 86400;
  const candles = Array.from({ length: count }, (_, i) => ({
    time: end / 1000 - (count - i) * step,
    open: 102,
    high: 104,
    low: 99,
    close: 100,
    volume: 12,
  }));
  if (count >= 20) {
    candles.at(-20).low = 95;
    candles.at(-9).high = 110;
  }
  if (count > 20) {
    candles.at(-21).low = 50;
    candles.at(-21).high = 300;
  }
  return {
    symbol: "BTC",
    pair: "BTC-USD",
    interval,
    source,
    synthetic: source === "Synthetic example",
    asOf: "2025-01-01T00:00:00Z",
    stale: false,
    close: 100,
    candles,
  };
}

test("uses only the final 20 completed bars and a single illustrative unit", () => {
  for (const count of [20, 21, 90]) {
    const snapshot = quote({ count });
    const before = structuredClone(snapshot);
    const result = paperScenario(snapshot);
    assert.deepEqual(result, {
      symbol: "BTC",
      pair: "BTC-USD",
      interval: "1h",
      source: "Coinbase Exchange",
      synthetic: false,
      asOf: snapshot.asOf,
      side: "long",
      quantity: 1,
      entry: 100,
      stop: 95,
      target: 110,
      ratio: 2,
    });
    assert.deepEqual(snapshot, before);
    assert.deepEqual(paperScenario(snapshot, now), result);
    assert.ok(Object.isFrozen(result));
  }
});

test("includes wicks and close of the final candle, ignoring text, sentiment and prior volume", () => {
  const snapshot = quote({ interval: "1d", source: "Imported CSV" });
  Object.assign(snapshot.candles.at(-1), { low: 90, high: 120, close: 110, volume: 0 });
  Object.assign(snapshot, { close: 110, volumeRatio: null });
  Object.defineProperty(snapshot, "headlines", {
    get() {
      throw Error("Unrelated text was read.");
    },
  });
  const result = paperScenario(snapshot, now);
  assert.equal(result.entry, 110);
  assert.equal(result.target, 120);
  assert.equal(result.stop, 90);
  assert.equal(result.ratio, 0.5);
  assert.equal(result.synthetic, false);
});

test("rejects incomplete, stale, mislabelled, unsupported or oversized snapshots", () => {
  for (const unusable of [null, undefined, {}, quote({ count: 19 }), quote({ count: 91 })])
    assert.equal(paperScenario(unusable, now), null);
  for (const fields of [
    { candles: null },
    { stale: true },
    { stale: undefined },
    { stale: 0 },
    { stale: "false" },
    { synthetic: true },
    { synthetic: undefined },
    { source: "Synthetic example" },
    { source: "Unverified" },
    { interval: "7m" },
    { pair: "ETH-USD" },
    { symbol: "<script>" },
    { asOf: null },
    { asOf: "2025-01-01T01:00:00Z" },
    { close: "100" },
    { close: 99 },
    { close: NaN },
  ])
    assert.equal(paperScenario({ ...quote(), ...fields }, now), null, JSON.stringify(fields));
});

test("rejects missing, duplicate, reversed and off-grid bars, even outside the range", () => {
  for (const edit of [
    (bars) => bars.splice(1, 1),
    (bars) => bars.splice(-4, 1),
    (bars) => bars.reverse(),
    (bars) => (bars[2] = { ...bars[1] }),
    (bars) => (bars[3] = null),
    (bars) => (bars[7].time += 1),
    (bars) => (bars[8].time = String(bars[8].time)),
  ]) {
    const snapshot = quote();
    edit(snapshot.candles);
    assert.equal(paperScenario(snapshot, now), null);
  }
  const shifted = quote();
  shifted.candles.forEach((bar) => bar.time--);
  shifted.asOf = "2024-12-31T23:59:59Z";
  assert.equal(paperScenario(shifted, now), null);
});

test("rejects impossible OHLC, strings and nonfinite, unsupported or invisible levels", () => {
  for (const fields of [
    { open: "100" },
    { close: null },
    { high: "108" },
    { low: -1 },
    { open: NaN },
    { low: 1e-9 },
    { high: 1e10 },
    { high: Infinity },
    { high: 101 },
    { low: 101 },
    { volume: "12" },
    { volume: NaN },
    { volume: -0.1 },
    { volume: Infinity },
  ]) {
    const snapshot = quote();
    Object.assign(snapshot.candles[12], fields);
    assert.equal(paperScenario(snapshot, now), null, JSON.stringify(fields));
  }
  for (const [low, high] of [
    [100, 100],
    [100, 101],
    [99, 100],
    [99, 100.000000001],
  ]) {
    const snapshot = quote();
    snapshot.candles.forEach((bar) => Object.assign(bar, { open: 100, low, high }));
    assert.equal(paperScenario(snapshot, now), null);
  }
});

test("checks the exact candle boundary at review and record, including a future close", () => {
  for (const interval of ["1h", "1d"]) {
    const snapshot = quote({ interval });
    const boundary = end + (interval === "1h" ? 3600000 : 86400000);
    assert.equal(paperScenario(snapshot, end - 1), null);
    const scenario = paperScenario(snapshot, end);
    assert.ok(scenario);
    assert.deepEqual(reviewableScenario(snapshot, scenario, boundary - 1), scenario);
    assert.equal(reviewableScenario(snapshot, scenario, boundary), null);
    assert.equal(reviewableScenario(snapshot, scenario, NaN), null);
    snapshot.stale = true;
    assert.equal(reviewableScenario(snapshot, scenario, now), null);
  }
});

test("review binds numbers, asset, data source, period and synthetic group to the chart", () => {
  const example = quote({ source: "Synthetic example" });
  const fresh = paperScenario(example, now);
  assert.ok(fresh.synthetic);
  assert.deepEqual(reviewableScenario(example, fresh, now), fresh);
  assert.equal(reviewableScenario(quote(), fresh, now), null);
  assert.equal(reviewableScenario(example, null, now), null);
  for (const edit of [
    { entry: 99 },
    { target: 115 },
    { stop: 94 },
    { ratio: 3 },
    { quantity: 2 },
    { side: "short" },
    { synthetic: false },
    { source: "Imported CSV" },
    { symbol: "SOL" },
    { pair: "SOL-USD" },
    { interval: "1d" },
    { asOf: "2025-01-01" },
  ])
    assert.equal(reviewableScenario(example, { ...fresh, ...edit }, now), null, JSON.stringify(edit));
  example.candles.at(-1).high = 112;
  assert.equal(reviewableScenario(example, fresh, now), null);
  assert.equal(paperScenario({ ...example, stale: true }, now), null);
});
