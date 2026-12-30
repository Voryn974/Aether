// Pure rules for the offline practice exercises. All prices are fictional.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  START_BALANCE,
  confirm,
  dollars,
  exercises,
  lastBar,
  quote,
  remaining,
  resolve,
  reveal,
  sell,
  skip,
  startRun,
  visible,
} from "../aether/ui/practice-plan.js";

const form = ({ units, stop, target }, fields = {}) => ({ units, stop, target, fee: 0.1, ...fields });
const [climb, fall, both, flat] = exercises;
const open = (item, fields) => confirm(startRun(item.id), form(item, fields));
function advance(run) {
  while (run.phase === "holding") run = reveal(run);
  return run;
}

test("the plan's check: $1,000, two units from $100 to $110 at 0.1% a side is $1,019.58", () => {
  const start = startRun(climb.id);
  assert.equal(dollars(start.cash), START_BALANCE);
  assert.equal(START_BALANCE, 1000);
  assert.equal(lastBar(start).close, 10000);
  const held = open(climb);
  assert.equal(dollars(held.cash), 799.8);
  assert.equal(dollars(held.position.atTarget), 1019.58);
  const end = advance(held);
  assert.deepEqual(end.outcome, { kind: "target", at: end.shown, price: 11000, assumed: false });
  assert.equal(dollars(end.cash), 1019.58);
  assert.equal(end.cash, 101958000000);
});

test("fictional series are well formed, gapless and leave candles to reveal", () => {
  assert.equal(new Set(exercises.map((item) => item.id)).size, exercises.length);
  for (const item of exercises) {
    assert.ok(item.visible >= 10 && item.candles.length - item.visible >= 10);
    item.candles.forEach((bar, i) => {
      for (const value of Object.values(bar)) assert.ok(Number.isSafeInteger(value) && value > 0);
      assert.ok(bar.low <= Math.min(bar.open, bar.close));
      assert.ok(bar.high >= Math.max(bar.open, bar.close));
      if (i) assert.equal(bar.open, item.candles[i - 1].close);
    });
    assert.ok(quote(startRun(item.id), form(item)));
  }
});

test("each exercise reaches its own kind of ending with the suggested levels", () => {
  assert.equal(advance(open(climb)).outcome.kind, "target");
  const stopped = advance(open(fall));
  assert.equal(stopped.outcome.kind, "stop");
  assert.equal(stopped.outcome.price, 4000);
  assert.ok(dollars(stopped.cash) < START_BALANCE);
  assert.equal(advance(open(both)).phase, "unclear");
  const ended = advance(open(flat));
  assert.equal(ended.outcome.kind, "ended");
  assert.equal(ended.outcome.price, lastBar(ended).close);
  assert.equal(remaining(ended), 0);
});

test("waiting reveals exactly one candle and never opens a position", () => {
  for (const item of exercises) {
    let run = startRun(item.id);
    while (remaining(run)) {
      const next = reveal(run);
      assert.equal(next.shown, run.shown + 1);
      assert.equal(visible(next).length, next.shown);
      assert.equal(next.position, null);
      assert.equal(dollars(next.cash), START_BALANCE);
      run = next;
    }
    assert.equal(run.outcome.kind, "waited");
    assert.throws(() => reveal(run), /No candles/);
  }
});

test("skipping ends the decision, keeps the balance and still allows a look ahead", () => {
  const run = skip(startRun(climb.id));
  assert.equal(run.outcome.kind, "skipped");
  const later = reveal(run);
  assert.equal(later.shown, run.shown + 1);
  assert.deepEqual(later.outcome, run.outcome);
  assert.equal(dollars(later.cash), START_BALANCE);
  assert.throws(() => skip(run), /moved on/);
  assert.throws(() => confirm(run, form(climb)), /moved on/);
});

test("a candle that reaches both levels pauses until the learner decides", () => {
  const run = advance(open(both));
  const bar = lastBar(run);
  assert.ok(bar.low <= run.position.stop && bar.high >= run.position.target);
  assert.equal(run.outcome, null);
  assert.equal(run.cash, run.position.cash);
  assert.throws(() => reveal(run), /Decide/);
  assert.throws(() => sell(run), /no open/);
  assert.throws(() => resolve(run, "best"), /Choose/);
  const low = resolve(run, "stop"),
    high = resolve(run, "target"),
    unsure = resolve(run, "unknown");
  assert.ok(low.outcome.assumed && high.outcome.assumed);
  assert.equal(low.cash, run.position.atStop);
  assert.equal(high.cash, run.position.atTarget);
  assert.equal(unsure.cash, null);
  assert.equal(unsure.outcome.kind, "unknown");
  assert.equal(reveal(unsure).cash, null);
  assert.throws(() => resolve(open(both), "stop"), /not in question/);
});

test("exact touches count, and the purchase candle itself cannot trigger a sale", () => {
  const start = startRun(climb.id);
  const next = climb.candles[start.shown];
  const touch = (fields) => reveal(open(climb, fields));
  assert.equal(touch({ stop: next.low / 100, target: 200 }).outcome.kind, "stop");
  assert.equal(touch({ stop: (next.low - 1) / 100, target: 200 }).phase, "holding");
  assert.equal(touch({ stop: 1, target: next.high / 100 }).outcome.kind, "target");
  assert.equal(touch({ stop: 1, target: (next.high + 1) / 100 }).phase, "holding");
  assert.equal(touch({ stop: next.low / 100, target: next.high / 100 }).phase, "unclear");
  // The purchase candle already spans both of these levels.
  const entry = lastBar(start);
  assert.ok(entry.low < 9999 && entry.high > 10001);
  assert.equal(open(climb, { stop: 99.99, target: 100.01 }).phase, "holding");
});

test("an early sale uses the last revealed close", () => {
  const run = sell(reveal(open(climb)));
  assert.equal(run.outcome.price, lastBar(run).close);
  assert.equal(dollars(run.cash), 1000.9986);
  assert.throws(() => sell(run), /no open/);
});

test("rejects unusable or unaffordable purchases without changing the run", () => {
  const start = startRun(climb.id);
  for (const fields of [
    { units: 0 },
    { units: -1 },
    { units: NaN },
    { units: "2" },
    { units: 1.005 },
    { units: 10 },
    { units: 10001 },
    { stop: 0 },
    { stop: 100 },
    { stop: 101 },
    { target: 100 },
    { target: 99 },
    { target: Infinity },
    { fee: -0.1 },
    { fee: 5.01 },
    { fee: 0.001 },
  ])
    assert.throws(() => confirm(start, form(climb, fields)), Error, JSON.stringify(fields));
  assert.equal(start.phase, "decide");
  assert.equal(confirm(start, form(climb, { units: 10, fee: 0 })).cash, 0);
  assert.equal(confirm(start, form(climb, { units: 0.01 })).position.units, 1);
});

test("the exercise has no route to prices, models, storage or orders", () => {
  for (const name of ["practice-plan.js", "practice.js"]) {
    const source = readFileSync(new URL("../aether/ui/" + name, import.meta.url), "utf8");
    assert.doesNotMatch(source, /\bfetch\s*\(|ctx\.(?:api|job)|localStorage|Math\.random|Date\.now/);
    const imports = [...source.matchAll(/from "(.+?)"/g)].map((match) => match[1]);
    assert.ok(imports.every((file) => ["./kit.js", "./practice-plan.js"].includes(file)));
  }
});
