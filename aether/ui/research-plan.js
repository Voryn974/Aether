// Local proposal only. The caller must review the plan and approve each data source.
const names = new Map([
  ["bitcoin", "BTC"],
  ["ethereum", "ETH"],
  ["ether", "ETH"],
  ["solana", "SOL"],
  ["cardano", "ADA"],
  ["avalanche", "AVAX"],
  ["dogecoin", "DOGE"],
  ["chainlink", "LINK"],
  ["litecoin", "LTC"],
  ["ripple", "XRP"],
  ["bitcoin cash", "BCH"],
]);
const catalog = [...new Set(names.values())];
const maxText = 8192;
const maxMarkets = 6;

// Long names go first so "Bitcoin Cash" never matches Bitcoin as well.
const assetWords =
  /(?<![\p{L}\p{N}_])(\$?)(bitcoin[ -](?:cash|gold|sv)|ethereum[ -]classic|wrapped bitcoin|binance coin|[a-z][a-z0-9]{0,14})(?![\p{L}\p{N}_])/giu;
const otherAssets =
  /^(?:bitcoin gold|bitcoin sv|ethereum classic|wrapped bitcoin|bnb|binance coin|usdt|usdc|tether|monero|xmr|pepe|shib|polkadot|polygon|matic|sui|aapl|tsla|nvda|wbtc|dot|xlm|trx|ton)$/;
const ordinary = new Set(
  (
    "AVOID ADD ALL ALSO AND ARE AS AT BUT BY CAN DAY DO FOR FROM HOW IN IS IT NEWS NO NOT OF OFF ON OR OUT " +
    "THE TO VS WAS WHY WITH TODAY DAILY HOURLY WEEKLY MONTHLY MIN HR HRS ONLY USE PLEASE CHECK SHOW PRICE " +
    "VOLUME ALERT USD US UK EU UTC AI API ETF ETFS SEC FED CPI GDP FOMC ATH ATL RSI EMA SMA MACD TVL NFT " +
    "NFTS DEX CEX OHLC OHLCV CSV RSS FNG VOL APR APY ROI CHIEF SCOUT SENTIMENT CHARTS SKEPTIC TEAM"
  ).split(" "),
);
function validSymbols(input) {
  const list = Array.isArray(input) ? input.slice(0, 64) : [];
  return [...new Set(list.filter((symbol) => catalog.includes(symbol)))];
}

function assets(text, allowed, question = false) {
  const selected = new Set(),
    excluded = new Set(),
    unsupported = new Set();
  let end = 0,
    narrow = false,
    omit = false;
  for (const match of text.matchAll(assetWords)) {
    if (match.index < end) continue;
    const [, cash, raw] = match;
    const name = raw.toLowerCase().replace("-", " ");
    const compact = name.match(/^([a-z]{2,7})(usd[ct]?)$/);
    const code = names.get(name) || (compact?.[1] || name).toUpperCase();
    const tail = text.slice(match.index + match[0].length, match.index + match[0].length + 20);
    const pair = question
      ? tail.match(/^\s*(?:\/\s*([a-z]{2,6})|-(usd[ct]?|eur|gbp|jpy|btc|eth))\b/i)
      : null;
    const quote = (compact?.[2] || pair?.[1] || pair?.[2])?.toUpperCase();
    // "Link the chart" is not a request for Chainlink.
    if (code === "LINK" && name === "link" && !cash && !quote && raw !== "LINK") continue;
    if (!catalog.includes(code)) {
      const ticker = /^[A-Z][A-Z0-9]{1,6}$/.test(raw) && !ordinary.has(raw);
      if (!cash && !ticker && !otherAssets.test(name) && quote !== "USD") continue;
    }
    const previous = text.slice(Math.max(end, match.index - 40), match.index);
    omit =
      question &&
      (/\b(?:drop|remove|skip|except|exclude|without|not|omit|ignore|minus)\s*$/i.test(previous) ||
        (omit && /^\s*(?:,|and|or|&|, and)\s*$/i.test(previous)));
    end = match.index + match[0].length + (pair?.[0].length || 0);
    if (omit) {
      excluded.add(code);
      continue;
    }
    if (!allowed.includes(code) || (quote && quote !== "USD")) {
      unsupported.add(quote ? code + "/" + quote : code);
      continue;
    }
    // Keep "instead" scoped to an asset, not a change of interval or source.
    if (
      question &&
      (/\b(?:focus (?:only )?on|switch to|instead(?: compare)?|just|solely|restrict to|limit(?: it)? to|only(?: on| compare)?)\s+$/i.test(
        previous,
      ) ||
        /^\s+(?:only|instead)\b/i.test(text.slice(end, end + 16)))
    )
      narrow = true;
    selected.add(code);
  }
  return { selected, excluded, unsupported, narrow };
}

function chartInterval(text, fallback, warnings) {
  const found = new Set();
  let ambiguous = false;
  const periods =
    /\b(?:(one|\d+)[ -]?(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h|days?|d|weeks?|w|months?|years?)|hourly|daily|weekly|monthly|quarterly|yearly|intraday|real[ -]?time|(?:this|last|past|next) (?:week|month|year))\b/g;
  for (const [term, amount, unit] of text.matchAll(periods)) {
    const n = amount === "one" ? 1 : Number(amount);
    if (
      term === "hourly" ||
      (n === 1 && unit?.startsWith("h")) ||
      (n === 60 && /^(?:minutes?|mins?|m)$/.test(unit))
    )
      found.add("1h");
    else if (term === "daily" || (n === 1 && unit?.startsWith("d"))) found.add("1d");
    else ambiguous = true;
  }
  if (ambiguous || found.size > 1)
    warnings.push(
      "Check the timeframe. Only one interval and up to 90 completed hourly or daily candles are available.",
    );
  return found.size === 1 ? [...found][0] : fallback;
}

function validThreshold(n) {
  return Number.isFinite(n) && n >= 1 && n <= 100 && Number.isInteger(n * 10);
}

function volumeThreshold(text, fallback, warnings) {
  const found = new Set();
  const multiples =
    /(?<![\w.])([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*(?:x\b|×|times\b|[ -]?fold\b)|\b(twice|double|triple|two times|three times)\b|(?:\bx|×)\s*(\d+(?:\.\d+)?)\b/g;
  for (const match of text.matchAll(multiples)) {
    const context = text.slice(Math.max(0, match.index - 46), match.index + match[0].length + 46);
    if (!/\b(?:volumes?|vol|threshold|alert|spikes?)\b/.test(context) && match[0] !== text) continue;
    if (/\b(?:leverage|leveraged|return|returns)\b/.test(context)) continue;
    found.add(match[2] ? (/^(?:triple|three)/.test(match[2]) ? 3 : 2) : Number(match[1] || match[3]));
  }
  if (!found.size) return fallback;
  const [value] = found;
  if (found.size === 1 && validThreshold(value)) return value;
  warnings.push("Check the volume threshold. Choose one multiple from 1× through 100× in steps of 0.1.");
  return fallback;
}

function sources(text, options) {
  const result = {
    news: !options.followUp || options.news !== false,
    sentiment: !options.followUp || options.sentiment !== false,
  };
  const terms = text
    .replace(/\b(?:headlines?|news(?:feeds?)?|coindesk|rss)\b/g, "news")
    .replace(
      /\b(?:fear\s*(?:and|&|\/)\s*greed(?: index)?|fng|market mood|sentiment|alternative\.me)\b/g,
      "sentiment",
    );
  const disabled =
    /\b(?:no|neither|not|don['’]t|omit|skip|drop|ignore|exclude|avoid|without|disable|turn off|leave out)(?: (?:use|using|include|read|get|fetch|fetching|check|pull|show|all|any|the|live|online|recent|latest|market|public|external|associated|crypto|social|media)){0,5} $/;
  const enabled =
    /\b(?:use|include|add|keep|get|show|check|enable|with|turn on)(?: (?:the|recent|latest|market|crypto)){0,4} $/;
  let prior;
  for (const match of terms.matchAll(/\b(news|sentiment)\b/g)) {
    const key = match[1];
    const start = match.index;
    const end = start + key.length;
    const before = terms.slice(Math.max(0, start - 75), start);
    const after = terms.slice(end, end + 24);
    const paired = prior && /^\s*(?:,|and|or|nor|&|\/)\s*(?:the )?$/.test(terms.slice(prior.end, start));
    if (disabled.test(before) || /^\s*(?:off|disabled|excluded)\b/.test(after)) {
      result[key] = false;
      if (paired) result[prior.key] = false;
    } else if (enabled.test(before) || /^\s*(?:on|enabled)\b/.test(after)) result[key] = true;
    else if (paired) result[key] = result[prior.key];
    prior = { key, end };
  }
  if (
    /\b(?:only (?:price|chart|candle|volume)s?|(?:price|chart|candle|volume)s? only|no external sources|offline)\b/.test(
      terms,
    )
  )
    result.news = result.sentiment = false;
  return result;
}

// Propose a single speaker only for a direct address. Merely asking about
// "sentiment" or "charts" should leave a team discussion intact.
export function addressedRole(question) {
  const text = question.trim().slice(0, maxText);
  const match = text.match(
    /^(?:(@)|((?:please\s+)?(?:ask|have)\s+(?:only\s+)?(?:the\s+)?))?(Scout|News|Sentiment|Charts|Skeptic|Chief)\b(.*)/i,
  );
  if (!match) return null;
  const [, at, verb, raw, rest] = match;
  if (
    /^\s*(?:[,&]?\s*(?:and|or|&)\s+|,\s*@?(?:Scout|News|Sentiment|Charts|Skeptic|Chief)\b)/i.test(rest)
  )
    return null;
  if (
    !at &&
    !verb &&
    !/^\s*(?::|only\b)/i.test(rest) &&
    !(/^(?:Scout|Skeptic|Chief)$/i.test(raw) && /^\s*,/.test(rest))
  )
    return null;
  return raw[0].toUpperCase() + raw.slice(1).toLowerCase();
}

export function proposePlan(text, options = {}) {
  const warnings = [];
  const supported = validSymbols(options.symbols ?? catalog);
  const defaults = validSymbols(options.watchlist).filter((id) => supported.includes(id));
  const input = typeof text === "string" ? text : "";
  const question = input.slice(0, maxText).replace(/\s+/g, " ").trim();
  const lower = question.toLowerCase();
  const { selected, excluded, unsupported, narrow } = assets(question, supported, true);
  if (unsupported.size) {
    const labels = [...unsupported].slice(0, 6).join(", ");
    warnings.push("Unsupported markets omitted (" + labels + "). Only listed USD pairs are available.");
  }
  const extend = options.followUp && !narrow;
  const keep = !selected.size ? !unsupported.size : extend;
  const requested = [...new Set([...(keep ? defaults : []), ...selected])].filter(
    (s) => !excluded.has(s),
  );
  if (requested.length > maxMarkets)
    warnings.push(
      "Choose up to six assets. This proposal omits " + requested.slice(maxMarkets).join(", ") + ".",
    );
  if (!requested.length) warnings.push("Select at least one supported USD market before continuing.");
  const feeds = sources(lower, options);
  if (input.length > maxText) {
    feeds.news = feeds.sentiment = false;
    warnings.push("Only the first 8,192 characters were read. Review the assets and sources.");
  }
  const disconnected =
    /\b(?:offline|off-line|local[ -]only|(?:keep|stay|run) (?:this |it )?local|stay off the internet)\b/;
  const noNetwork =
    /\b(?:no|without|block|avoid|disable|never|not|don['’]t)(?: (?:use|using|make|allow|send|connect to|access|any|the)){0,3} (?:internet|network|go(?:ing)? online|(?:web|external) (?:access|network|requests?|connections?|calls?|services?|data|sources?))\b/;
  if (disconnected.test(lower) || noNetwork.test(lower)) {
    feeds.news = feeds.sentiment = false;
    feeds.offline = true;
    warnings.push(
      "Fresh prices require internet access. Use Practice data and local models for offline research.",
    );
  }
  return {
    symbols: requested.slice(0, maxMarkets),
    interval: chartInterval(lower, options.interval === "1d" ? "1d" : "1h", warnings),
    threshold: volumeThreshold(
      lower,
      validThreshold(options.threshold) ? options.threshold : 2,
      warnings,
    ),
    ...feeds,
    warnings,
  };
}

// Respect the feed's order among equally relevant stories. Never backfill with
// unrelated items. Return the unmodified objects so the displayed source survives.
export function chooseHeadlines(items, symbols, limit = 4) {
  const allowed = validSymbols(symbols);
  if (!Array.isArray(items) || !allowed.length || !Number.isInteger(limit) || limit < 1) return [];
  const seen = new Set(),
    candidates = [];
  // The desktop feed exposes at most twenty titles of 300 characters each.
  for (const item of items.slice(0, 20)) {
    if (typeof item?.title !== "string" || item.title.length > 300) continue;
    const title = item.title.trim().replace(/\s+/g, " ");
    const key = title.toLowerCase();
    if (!title || seen.has(key)) continue;
    const { selected } = assets(title, allowed);
    if (!selected.size) continue;
    seen.add(key);
    candidates.push({ item, selected });
  }

  // Cover as many chosen markets as possible before repeating the busiest one.
  const missing = new Set(allowed);
  const picks = [];
  while (candidates.length && picks.length < limit) {
    let best = 0,
      score = -1;
    for (const [index, { selected }] of candidates.entries()) {
      const coverage = [...selected].filter((id) => missing.has(id)).length;
      if (coverage > score) {
        best = index;
        score = coverage;
      }
    }
    const [chosen] = candidates.splice(best, 1);
    picks.push(chosen.item);
    for (const id of chosen.selected) missing.delete(id);
  }
  return picks;
}
