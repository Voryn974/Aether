// Pure rules for the offline practice exercises. Prices are fictional and fixed
// in this file. No clock, storage, model, network or order code belongs here.
//
// Amounts stay in whole numbers so fees never pick up binary rounding errors.
// Prices are cents, units are hundredths, and a fee is hundredths of a percent.
// Price × units × 10,000 and price × units × fee both land on 1e-8 USD.
const DOLLAR = 1e8;
const FULL_FEE = 10000;
export const START_BALANCE = 1000;

// Each bar is [close, wick above the body, wick below the body] in cents. It
// opens at the previous close, so a fill can never depend on a price gap.
function series(open, bars) {
  let last = open;
  return Object.freeze(
    bars.map(([close, up, down]) => {
      const bar = Object.freeze({
        open: last,
        high: Math.max(last, close) + up,
        low: Math.min(last, close) - down,
        close,
      });
      last = close;
      return bar;
    }),
  );
}

// Titles stay neutral. A name such as "Breakout" would give away the ending.
// prettier-ignore
export const exercises = Object.freeze([
  {
    id: "one", title: "Exercise 1", visible: 14, units: 2, stop: 95, target: 110,
    candles: series(9720, [
      [9790, 35, 40], [9750, 55, 30], [9835, 25, 45], [9905, 40, 20], [9860, 60, 35],
      [9930, 30, 50], [9885, 45, 40], [9965, 35, 25], [10040, 50, 30], [9990, 40, 55],
      [9925, 30, 45], [9980, 45, 35], [10035, 30, 40], [10000, 40, 30],
      [10070, 35, 60], [9960, 40, 70], [9870, 25, 65], [9955, 45, 30], [10090, 40, 25],
      [10210, 55, 35], [10165, 45, 50], [10320, 35, 30], [10460, 60, 25], [10410, 50, 60],
      [10610, 45, 35], [10780, 70, 40], [10920, 130, 45], [10850, 65, 70], [10790, 40, 55],
      [10875, 50, 45],
    ]),
  },
  {
    id: "two", title: "Exercise 2", visible: 14, units: 5, stop: 40, target: 46,
    candles: series(4050, [
      [4075, 15, 20], [4110, 20, 10], [4090, 25, 15], [4135, 15, 20], [4160, 20, 15],
      [4120, 15, 25], [4155, 20, 10], [4190, 25, 15], [4175, 15, 20], [4215, 20, 15],
      [4240, 30, 10], [4205, 15, 25], [4225, 20, 15], [4200, 15, 20],
      [4245, 20, 15], [4290, 25, 20], [4335, 30, 15], [4310, 35, 20], [4260, 15, 25],
      [4280, 20, 15], [4205, 10, 30], [4150, 20, 15], [4095, 15, 20], [4020, 10, 45],
      [3965, 25, 20], [3990, 30, 25], [3920, 15, 35], [3945, 20, 20],
    ]),
  },
  {
    id: "three", title: "Exercise 3", visible: 14, units: 1, stop: 242, target: 262,
    candles: series(24600, [
      [24720, 60, 90], [24850, 80, 50], [24790, 70, 85], [24930, 65, 40], [25080, 90, 60],
      [25020, 75, 95], [24910, 50, 80], [24980, 85, 60], [25110, 70, 45], [25060, 95, 70],
      [24940, 55, 90], [24890, 60, 75], [24960, 80, 65], [25000, 70, 55],
      [25110, 90, 60], [25060, 80, 95], [24950, 60, 110], [25080, 95, 50], [25040, 75, 80],
      [25210, 1190, 940], [25380, 110, 70], [25290, 90, 120], [25160, 60, 105], [25240, 95, 60],
    ]),
  },
  {
    id: "four", title: "Exercise 4", visible: 14, units: 10, stop: 17.2, target: 19.6,
    candles: series(1840, [
      [1825, 8, 10], [1832, 12, 6], [1815, 7, 11], [1806, 10, 8], [1819, 9, 7],
      [1811, 12, 9], [1798, 6, 12], [1807, 11, 8], [1795, 8, 10], [1788, 9, 7],
      [1801, 10, 6], [1809, 12, 9], [1796, 7, 11], [1800, 9, 8],
      [1812, 10, 7], [1804, 13, 9], [1793, 6, 12], [1785, 9, 10], [1797, 11, 6],
      [1810, 12, 8], [1822, 14, 7], [1816, 9, 11], [1803, 7, 10], [1794, 10, 9],
      [1806, 12, 7], [1813, 11, 9],
    ]),
  },
].map(Object.freeze));

export const find = (id) => exercises.find((item) => item.id === id);
export const visible = (run) => find(run.id).candles.slice(0, run.shown);
export const lastBar = (run) => find(run.id).candles[run.shown - 1];
export const remaining = (run) => find(run.id).candles.length - run.shown;
export const dollars = (amount) => amount / DOLLAR;

function whole(value, name, maximum) {
  const scaled = Math.round(value * 100);
  if (typeof value !== "number" || !Number.isFinite(value) || Math.abs(value * 100 - scaled) > 1e-6)
    throw Error(name + " needs a number with up to two decimal places.");
  if (scaled < 0 || scaled > maximum * 100)
    throw Error(name + " must be between 0 and " + maximum.toLocaleString("en-US") + ".");
  return scaled;
}

// What a sale at this price would leave in the simulated account.
function settle(position, price) {
  return position.cash + price * position.units * (FULL_FEE - position.fee);
}

// Check a proposed purchase at the last revealed close without changing the run.
export function quote(run, form) {
  if (run.phase !== "decide") throw Error("This exercise has already moved on.");
  const entry = lastBar(run).close;
  const units = whole(form.units, "Units", 10000);
  const stop = whole(form.stop, "Stop", 1e6);
  const target = whole(form.target, "Target", 1e6);
  const fee = whole(form.fee, "Fee per side", 5);
  if (!units) throw Error("Choose at least 0.01 units.");
  if (!(stop > 0 && stop < entry && entry < target))
    throw Error("Place the stop below the last close and the target above it.");
  const cost = entry * units * (FULL_FEE + fee);
  if (cost > run.cash) throw Error("This costs more than the simulated balance. Choose fewer units.");
  const position = { entry, units, stop, target, fee, cost, opened: run.shown, cash: run.cash - cost };
  return Object.freeze({
    ...position,
    atStop: settle(position, stop),
    atTarget: settle(position, target),
  });
}

export function startRun(id) {
  const { visible: shown } = find(id);
  return Object.freeze({
    id,
    shown,
    phase: "decide",
    cash: START_BALANCE * DOLLAR,
    position: null,
    outcome: null,
  });
}
const change = (run, fields) => Object.freeze({ ...run, ...fields });
const finish = (run, kind, fields = {}) =>
  change(run, { phase: "done", outcome: Object.freeze({ kind, at: run.shown, ...fields }) });
function sold(run, kind, price, assumed = false) {
  return finish(change(run, { cash: settle(run.position, price) }), kind, { price, assumed });
}

export function skip(run) {
  if (run.phase !== "decide") throw Error("This exercise has already moved on.");
  return finish(run, "skipped");
}
export function confirm(run, form) {
  const position = quote(run, form);
  if (!remaining(run)) throw Error("No candles are left. Start this exercise over.");
  return change(run, { phase: "holding", position, cash: position.cash });
}

// Reveal exactly one candle. A position is checked only against candles that
// follow its purchase. Touching a level counts as reaching it.
export function reveal(run) {
  if (run.phase === "unclear") throw Error("Decide how to record this candle first.");
  if (!remaining(run)) throw Error("No candles are left. Start this exercise over.");
  const next = change(run, { shown: run.shown + 1 });
  const ended = !remaining(next);
  if (run.phase === "decide") return ended ? finish(next, "waited") : next;
  if (run.phase === "done") return next;
  const bar = lastBar(next);
  const { stop, target } = run.position;
  const low = bar.low <= stop,
    high = bar.high >= target;
  if (low && high) return change(next, { phase: "unclear" });
  if (low) return sold(next, "stop", stop);
  if (high) return sold(next, "target", target);
  return ended ? sold(next, "ended", bar.close) : next;
}
export function sell(run) {
  if (run.phase !== "holding") throw Error("There is no open simulated position to sell.");
  return sold(run, "sold", lastBar(run).close);
}

// One candle cannot show which level came first. The learner may record an
// assumption, or leave the result open. The app never picks one for them.
export function resolve(run, choice) {
  if (run.phase !== "unclear") throw Error("The order of this candle is not in question.");
  if (choice === "stop" || choice === "target") return sold(run, choice, run.position[choice], true);
  if (choice === "unknown") return change(finish(run, "unknown"), { cash: null });
  throw Error("Choose how to record this candle.");
}
