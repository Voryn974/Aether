// A closed-bar exercise. No model output, external lookup or order action.
import { icon } from "./icons.js";

const windowSize = 20;
const syntheticSource = "Synthetic example";
const sources = new Set([syntheticSource, "Coinbase Exchange", "Imported CSV"]);
const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 8,
});
const price = (n) => Number.isFinite(n) && n >= 1e-8 && n <= 1e9;

// The snapshot supplies the stale flag. UI callers also supply their clock in
// milliseconds, since a modal can remain open across a candle boundary.
export function paperScenario(snapshot, now) {
  if (!snapshot || snapshot.stale !== false) return null;
  const { candles, interval, asOf, source, synthetic, symbol, pair, close } = snapshot;
  const step = interval === "1h" ? 3600 : interval === "1d" ? 86400 : 0;
  if (
    !step ||
    !sources.has(source) ||
    synthetic !== (source === syntheticSource) ||
    typeof symbol !== "string" ||
    !/^[A-Z]{2,8}$/.test(symbol) ||
    pair !== symbol + "-USD" ||
    !Array.isArray(candles) ||
    candles.length < windowSize ||
    candles.length > 90 ||
    typeof asOf !== "string" ||
    !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(asOf)
  )
    return null;
  const end = Date.parse(asOf);
  if (
    !Number.isFinite(end) ||
    new Date(end).toISOString().replace(".000Z", "Z") !== asOf ||
    (now !== undefined &&
      (!Number.isFinite(now) || end > now || (!synthetic && end + step * 1000 <= now)))
  )
    return null;
  let stop = Infinity,
    target = -Infinity;
  for (let i = 0; i < candles.length; i++) {
    const bar = candles[i];
    // Check the entire snapshot for gaps and overlaps. Never fill a missing bar.
    if (
      !bar ||
      bar.time !== end / 1000 - (candles.length - i) * step ||
      bar.time < 1230768000 ||
      bar.time % step ||
      ![bar.open, bar.high, bar.low, bar.close].every(price) ||
      bar.low > Math.min(bar.open, bar.close) ||
      bar.high < Math.max(bar.open, bar.close) ||
      !Number.isFinite(bar.volume) ||
      bar.volume < 0 ||
      bar.volume > 1e15
    )
      return null;
    if (i >= candles.length - windowSize) {
      stop = Math.min(stop, bar.low);
      target = Math.max(target, bar.high);
    }
  }
  const entry = candles.at(-1).close;
  if (entry !== close || !(stop < entry && entry < target)) return null;
  // Both distances must remain visible at the paper journal's price precision.
  if (entry.toFixed(8) === stop.toFixed(8) || entry.toFixed(8) === target.toFixed(8)) return null;
  const ratio = (target - entry) / (entry - stop);
  return Object.freeze({
    symbol,
    pair,
    interval,
    asOf,
    source,
    synthetic,
    side: "long",
    quantity: 1,
    entry,
    stop,
    target,
    ratio,
  });
}

// Rebuild the proposed values from the current chart. Only the reviewed form
// may subsequently change the prices, direction or units.
export function reviewableScenario(snapshot, proposed, now) {
  const fresh = paperScenario(snapshot, now);
  if (!fresh || !proposed || Object.keys(fresh).some((key) => proposed[key] !== fresh[key])) return null;
  return fresh;
}

function element(tag, cls, ...children) {
  const node = document.createElement(tag);
  node.className = cls;
  node.append(...children);
  return node;
}
function svg(tag, attrs) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}

function chart(snapshot, example) {
  const { target, entry, stop } = example;
  const y = (v) => 24 + 144 * ((target - v) / (target - stop));
  const at = y(entry);
  const plot = svg("svg", {
    class: "sc-plot",
    viewBox: "0 0 420 192",
    preserveAspectRatio: "none",
    role: "img",
    "aria-label":
      example.pair +
      " · Last 20 completed " +
      (example.interval === "1h" ? "hourly" : "daily") +
      " candles, oldest on the left. Guides show the range high, last close and range low.",
  });
  plot.append(
    svg("rect", { x: 0, y: 24, width: 378, height: at - 24, class: "sc-target sc-zone" }),
    svg("rect", { x: 0, y: at, width: 378, height: 168 - at, class: "sc-stop sc-zone" }),
    svg("path", { d: "M97 0V192M187 0V192M277 0V192M367 0V192M0 96H378", class: "sc-grid" }),
  );
  const rows = snapshot.candles.slice(-windowSize);
  rows.forEach((bar, i) => {
    const x = 16 + i * 18;
    const top = y(Math.max(bar.open, bar.close));
    const bottom = y(Math.min(bar.open, bar.close));
    const candle = svg("g", {
      class:
        "sc-candle " + (bar.close === bar.open ? "sc-flat" : bar.close > bar.open ? "sc-up" : "sc-down"),
    });
    candle.append(
      svg("line", { x1: x, x2: x, y1: y(bar.high), y2: y(bar.low) }),
      svg("rect", { x: x - 5, y: top, width: 10, height: Math.max(1.2, bottom - top), rx: 1 }),
    );
    plot.append(candle);
  });
  // A short leader connects the entry to a fixed label slot. Even an entry
  // near a boundary cannot cover the high or low label.
  plot.append(
    svg("path", { class: "sc-guide sc-target", d: "M0 24H420" }),
    svg("path", { class: "sc-guide sc-stop", d: "M0 168H420" }),
    svg("path", { class: "sc-guide sc-entry", d: "M0 " + at + "H378L406 96H420" }),
    svg("path", { class: "sc-ring", d: "M358 " + at + "h.01" }),
    svg("path", { class: "sc-point", d: "M358 " + at + "h.01" }),
  );
  const labels = element("dl", "sc-labels");
  for (const [title, value] of [
    ["Target", target],
    ["Entry", entry],
    ["Stop", stop],
  ]) {
    labels.append(
      element(
        "div",
        "sc-label sc-" + title.toLowerCase(),
        element("dt", "", title),
        element("dd", "", money.format(value)),
      ),
    );
  }
  return element("div", "sc-chart", plot, labels);
}

export function scenarioCard(snapshot, onReview) {
  const example = paperScenario(snapshot, Date.now());
  const head = element("div", "sc-head", element("h3", "", "Range exercise"));
  const card = element("section", "card sc-card", head);
  card.setAttribute("aria-label", "Hypothetical paper simulation");
  if (snapshot?.synthetic === true || snapshot?.source === syntheticSource)
    head.append(element("span", "chip warn sc-synthetic", "Synthetic prices"));
  if (!example) {
    const message = snapshot?.stale
      ? "This chart is stale. Refresh the data to review a simulation."
      : "Use a current chart with 20 consecutive completed candles and a close inside the range.";
    card.append(element("p", "hint", message));
    return card;
  }
  head.append(element("span", "sc-pair", example.pair + " · " + example.interval));
  const ratio =
    example.ratio < 0.01 || example.ratio >= 10000
      ? example.ratio.toExponential(2)
      : example.ratio.toFixed(2);
  const review = element("button", "secondary sc-review", "Review simulation", icon("arrow", 16));
  review.type = "button";
  review.onclick = () => {
    const checked = reviewableScenario(snapshot, example, Date.now());
    if (!checked) {
      card.replaceWith(scenarioCard(snapshot, onReview));
      return;
    }
    onReview(checked);
  };
  const details = element(
    "details",
    "sc-math",
    element("summary", "", "How the ratio works"),
    element(
      "p",
      "hint",
      "(Target − entry) ÷ (entry − stop). This compares distances only. It excludes fees, slippage and the odds of reaching either price.",
    ),
  );
  const about = element(
    "div",
    "sc-info",
    element(
      "div",
      "sc-ratio",
      element("span", "", "Reward / risk before costs"),
      element("strong", "", ratio + " : 1"),
    ),
    element(
      "p",
      "",
      "Hypothetical long using the last close. The low and high of the last 20 completed candles set the stop and target.",
    ),
    details,
    review,
  );
  const stamp = example.asOf.slice(0, 16).replace("T", " ") + " UTC";
  card.append(
    element(
      "div",
      "sc-body",
      element(
        "div",
        "sc-visual",
        chart(snapshot, example),
        element("div", "hint sc-source", example.source + " · " + stamp + " · USD"),
      ),
      about,
    ),
  );
  return card;
}
