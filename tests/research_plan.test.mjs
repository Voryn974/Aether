// Run with node --test tests/research_plan.test.mjs (Node 22.7 or newer).
import assert from "node:assert/strict";
import test from "node:test";
import { addressedRole, chooseHeadlines, proposePlan } from "../aether/ui/research-plan.js";

const symbols = Object.freeze(["BTC", "ETH", "SOL", "ADA", "AVAX", "DOGE", "LINK", "LTC", "XRP", "BCH"]);
const watchlist = Object.freeze(["BTC", "ETH"]);
const settings = Object.freeze({ symbols, watchlist, interval: "1d", threshold: 2 });
const plan = (question, overrides = {}) => proposePlan(question, { ...settings, ...overrides });
const feedback = (question, overrides) => plan(question, { followUp: true, ...overrides });

test("a plain question keeps the current list and settings without mutating them", () => {
  const proposal = plan("Why has volume risen so much?");
  assert.deepEqual(proposal, {
    symbols: ["BTC", "ETH"],
    interval: "1d",
    threshold: 2,
    news: true,
    sentiment: true,
    warnings: [],
  });
  proposal.symbols.pop();
  assert.deepEqual(plan("How does the market look?").symbols, watchlist);
});

test("aliases, cashtags, USD pairs and repeated symbols preserve first-mention order", () => {
  assert.deepEqual(plan("Solana, btc/USD, $eth, Ethereum and Bitcoin"), {
    ...plan("plain"),
    symbols: ["SOL", "BTC", "ETH"],
  });
  assert.deepEqual(plan("Ripple vs Litecoin, Dogecoin, Cardano, Avalanche and Chainlink").symbols, [
    "XRP",
    "LTC",
    "DOGE",
    "ADA",
    "AVAX",
    "LINK",
  ]);
  assert.deepEqual(plan("$LINK, ether, BCH-USD, XRPUSD, ada / usd").symbols, [
    "LINK",
    "ETH",
    "BCH",
    "XRP",
    "ADA",
  ]);
  assert.deepEqual(plan("Bitcoin Cash versus Bitcoin versus Bitcoin-Cash").symbols, ["BCH", "BTC"]);
  assert.deepEqual(plan("Link the chart of methods for ETH.").symbols, ["ETH"]);
  assert.deepEqual(plan("consolidation and volatility").symbols, watchlist);
});

test("only supported USD markets are proposed, never a substitute ticker", () => {
  for (const question of [
    "$BNB",
    "AAPL",
    "NEAR/USD",
    "Bitcoin Gold",
    "Ethereum Classic",
    "ETH/USDT",
    "BTC-EUR",
    "BTCUSDC",
    "ETH/BTC",
  ]) {
    const proposal = plan(question);
    assert.deepEqual(proposal.symbols, [], question);
    assert.match(proposal.warnings.join(" "), /unsupported/i, question);
  }
  const mixed = plan("Compare $eth, BNB and $btc", { symbols: ["BTC", "FOO"] });
  assert.deepEqual(mixed.symbols, ["BTC"]);
  assert.match(mixed.warnings.join(" "), /ETH/);
  assert.match(mixed.warnings.join(" "), /BNB/);
  assert.deepEqual(plan("$FOO", { symbols: ["FOO"] }).symbols, []);
  assert.deepEqual(plan("Review the market", { watchlist: ["BTC", "BTC", "QQQ"] }).symbols, ["BTC"]);
});

test("too many markets are visibly limited to six", () => {
  const proposal = plan(symbols.join(", "));
  assert.deepEqual(proposal.symbols, symbols.slice(0, 6));
  assert.match(proposal.warnings.join(" "), /six.*LINK.*BCH/);
  const extension = feedback("Also compare XRP", { watchlist: symbols.slice(0, 6) });
  assert.deepEqual(extension.symbols, symbols.slice(0, 6));
  assert.match(extension.warnings.join(" "), /XRP/);
});

test("follow-ups can expand, focus, remove or leave the previous list intact", () => {
  assert.deepEqual(feedback("Also compare SOL").symbols, ["BTC", "ETH", "SOL"]);
  assert.deepEqual(feedback("Also compare SOL, but use hourly candles instead.").symbols, [
    "BTC",
    "ETH",
    "SOL",
  ]);
  assert.deepEqual(feedback("Include Solana and Bitcoin").symbols, ["BTC", "ETH", "SOL"]);
  assert.deepEqual(feedback("Focus only on ETH").symbols, ["ETH"]);
  assert.deepEqual(feedback("ETH/USD instead").symbols, ["ETH"]);
  assert.deepEqual(feedback("Switch to ADA and DOGE instead.").symbols, ["ADA", "DOGE"]);
  assert.deepEqual(feedback("Drop Bitcoin and Ether", { watchlist: ["BTC", "ETH", "BCH"] }).symbols, [
    "BCH",
  ]);
  assert.deepEqual(feedback("Add XRP but remove ETH").symbols, ["BTC", "XRP"]);
  assert.deepEqual(feedback("Reconsider the volume threshold").symbols, watchlist);
  assert.deepEqual(plan("Compare SOL").symbols, ["SOL"]);
});

test("hourly and daily are the only chart intervals", () => {
  for (const period of ["1h", "one-hour", "hourly", "1 hr", "60 minutes"]) {
    const proposal = plan("Check XRP on " + period + " candles");
    assert.equal(proposal.interval, "1h", period);
    assert.deepEqual(proposal.warnings, [], period);
  }
  for (const period of ["daily", "1d", "one day", "1-day"]) {
    assert.equal(plan("Check SOL on " + period + " bars", { interval: "1h" }).interval, "1d", period);
  }
  for (const period of [
    "weekly",
    "1h or 1d",
    "15-minute",
    "4h",
    "last month",
    "past 30 days",
    "real time",
  ]) {
    const proposal = plan("Compare BTC on " + period + " charts");
    assert.equal(proposal.interval, "1d", period);
    assert.match(proposal.warnings.join(" "), /timeframe/, period);
  }
});

test("volume multiples match the desk’s 1–100 range and 0.1 step", () => {
  for (const [phrase, expected] of [
    ["2.5× volume spikes", 2.5],
    ["volume ≥ 3X", 3],
    ["volume is 4 times the average", 4],
    ["10-fold volume", 10],
    ["twice the typical volume", 2],
    ["triple volume", 3],
    ["threshold x1.8", 1.8],
    ["3x", 3],
  ]) {
    assert.equal(plan(phrase, { threshold: 1 }).threshold, expected, phrase);
  }
  for (const phrase of ["0.5x", "3.25x", "-3x", "101×", "2x or 4x"]) {
    const proposal = plan("Flag volume above " + phrase);
    assert.equal(proposal.threshold, 2, phrase);
    assert.match(proposal.warnings.join(" "), /threshold/, phrase);
  }
  assert.equal(plan("Check volume and 5x leverage").threshold, 2);
  assert.equal(plan("Is a 3x price target likely?").threshold, 2);
});

test("feed exclusions apply individually, jointly and in follow-up questions", () => {
  for (const [text, news, sentiment] of [
    ["Exclude news, include sentiment", false, true],
    ["Don't include headlines", false, true],
    ["No market sentiment, but get headlines", true, false],
    ["No headlines or sentiment", false, false],
    ["Skip all live news and sentiment", false, false],
    ["Without fetching any headlines", false, true],
    ["Do not fetch any recent crypto news or the Fear & Greed Index", false, false],
    ["Without CoinDesk or Alternative.me", false, false],
    ["Turn off sentiment", true, false],
    ["NEWS OFF", false, true],
    ["News and sentiment disabled", false, false],
    ["Prices only", false, false],
    ["No external requests", false, false],
  ]) {
    const proposal = plan(text);
    assert.deepEqual([proposal.news, proposal.sentiment], [news, sentiment], text);
  }
  const prior = { news: false, sentiment: false };
  assert.equal(feedback("also compare SOL", prior).news, false);
  assert.equal(feedback("focus on ETH", prior).sentiment, false);
  assert.equal(feedback("Include the news again", prior).news, true);
  assert.equal(feedback("Enable sentiment", prior).sentiment, true);
});

test("explicit offline requests disable both feeds and flag local-only approval", () => {
  for (const phrase of [
    "Keep this offline",
    "No external requests",
    "without network access",
    "No external connections",
    "Don't make any external calls",
    "Do not connect to the internet",
    "Do not go online",
    "Without using the network",
    "Local only",
  ]) {
    const proposal = plan(phrase);
    assert.equal(proposal.offline, true, phrase);
    assert.equal(proposal.news, false);
    assert.equal(proposal.sentiment, false);
    assert.match(proposal.warnings.join(" "), /Practice data/);
  }
  assert.equal(plan("No external news").offline, undefined);
  assert.equal(plan("Why has the Ethereum network slowed?").offline, undefined);
});

test("headline matching preserves original objects, skips unrelated stories and removes repeats", () => {
  const story = (title) => Object.freeze({ title, date: "feed timestamp" });
  const single = story("Ether advances on rising trading volume");
  const both = story("Ethereum and bitcoin diverge");
  const also = story("BTC/USD reports its third day of gains");
  const items = Object.freeze([
    story("Bitcoin Cash fees decline"),
    single,
    story("Consolidation remains the theme"),
    both,
    story("Ethereum Classic upgrade goes live"),
    also,
    story("ETHER   advances on rising trading volume"),
    story("An unrelated update"),
  ]);
  const picks = chooseHeadlines(items, watchlist);
  assert.deepEqual(picks, [both, single, also]);
  assert.equal(picks[0], both);
  assert.equal(picks[1], single);
  assert.deepEqual(chooseHeadlines(items, watchlist, 1), [both]);
  assert.deepEqual(chooseHeadlines(items, ["BCH"]), [items[0]]);
  assert.deepEqual(chooseHeadlines(items, ["SOL"]), []);
  assert.deepEqual(chooseHeadlines(items, ["DOGE"]), []);
});

test("one popular asset cannot crowd out every other matching asset", () => {
  const stories = ["BTC futures", "Bitcoin volume", "BTC holdings", "Cardano update"].map((title) => ({
    title,
  }));
  assert.deepEqual(chooseHeadlines(stories, ["BTC", "ADA"], 2), [stories[0], stories[3]]);
  assert.deepEqual(chooseHeadlines(stories, ["BTC"], 2), stories.slice(0, 2));
});

test("input limits, missing fields and absence of valid data stay bounded", () => {
  const proposal = plan("SOL " + "x".repeat(30000) + " BTC");
  assert.deepEqual(proposal.symbols, ["SOL"]);
  assert.equal(proposal.news, false);
  assert.equal(proposal.sentiment, false);
  assert.match(proposal.warnings.join(" "), /first 8,192/);
  assert.deepEqual(proposePlan(null, { symbols: [], watchlist: null }).symbols, []);
  assert.deepEqual(chooseHeadlines(null, symbols), []);
  assert.deepEqual(chooseHeadlines([null, {}, { title: 1 }], symbols), []);
  assert.deepEqual(chooseHeadlines([{ title: "SOL" }], symbols, -1), []);
  assert.deepEqual(chooseHeadlines([{ title: "BTC " + "x".repeat(300) }], symbols), []);
  const flood = Array.from({ length: 1000 }, (_, i) => ({ title: "ETH " + i }));
  assert.equal(chooseHeadlines(flood, symbols).length, 4);
  assert.equal(chooseHeadlines(flood, symbols, 1000).length, 20);
});

test("a direct address narrows the proposed speaker without treating topics as commands", () => {
  assert.equal(addressedRole("Skeptic, challenge that conclusion."), "Skeptic");
  assert.equal(addressedRole("@chief summarize the risk"), "Chief");
  assert.equal(addressedRole("Please ask the Scout to check ETH"), "Scout");
  assert.equal(addressedRole("CHARTS: how wide was the range?"), "Charts");
  assert.equal(addressedRole("Have only the News role check SOL"), "News");
  for (const question of [
    "Sentiment for BTC?",
    "News, charts and mood",
    "Ask Scout and Chief to weigh in",
    "Charts for SOL",
    "Check with the skeptic",
  ])
    assert.equal(addressedRole(question), null);
  assert.deepEqual(plan("CHIEF: explain that again").symbols, watchlist);
});
