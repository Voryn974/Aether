// The dashboard owns this session's charts, public data consent and notes.
// Discussion and paper fills have independent controls in desk.js and paper.js.
// Practice trades in practice.js use fictional prices and share none of this data.
import {
  make,
  box,
  row,
  stack,
  hint,
  heading,
  chip,
  btn,
  tool,
  field,
  input,
  select,
  group,
  notice,
  toast,
  modal,
  closeModal,
  commitButton,
  editArea,
  numberField,
} from "./kit.js";
import { initDesk } from "./desk.js";
import { initPaper } from "./paper.js";
import { initPractice } from "./practice.js";
import { initResearch } from "./research.js";
import { scenarioCard } from "./scenario.js";

const DISCLAIMER = "AI-generated analysis may be inaccurate and cannot be taken as financial advice.";
const SOURCES = [
  ["sample", "Synthetic example"],
  ["csv", "Local CSV"],
  ["public", "Coinbase"],
];
const INTERVALS = [
  ["1h", "1 hour"],
  ["1d", "1 day"],
];
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 });
const price = (value) => {
  if (!Number.isFinite(value)) return "—";
  if (value >= 1e7) return "$" + compact.format(value);
  if (value > 0 && value < 0.000001) return "$" + value.toExponential(3);
  return (
    "$" +
    value.toLocaleString("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: value < 1 ? 6 : value < 10 ? 4 : 2,
    })
  );
};
const decimal = (n) => (Math.abs(n) >= 1000 ? compact.format(n) : n.toFixed(2));
const ratio = (n) => (Number.isFinite(n) ? decimal(n) + "×" : "Unavailable");
const utc = (time) => new Date(time).toISOString().slice(0, 16).replace("T", " ") + " UTC";
const intervalMs = (interval) => (interval === "1d" ? 24 : 1) * 3600000;
const isStale = (snapshot) =>
  !snapshot.synthetic &&
  (snapshot.stale || Date.parse(snapshot.asOf) + intervalMs(snapshot.interval) <= Date.now());
const isGap = (bars, i, interval) =>
  i > 0 && (bars[i].time - bars[i - 1].time) * 1000 > intervalMs(interval);
function change(snapshot) {
  const pct = snapshot?.changePct;
  const label = Number.isFinite(pct) ? (pct > 0 ? "+" : "") + decimal(pct) + "%" : "—";
  const node = make("span", "mk-change" + (pct > 0 ? " good" : pct < 0 ? " bad" : ""), label);
  node.title = "Close change from the previous completed interval";
  return node;
}
function svg(tag, attrs, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
  if (text !== undefined) node.textContent = text;
  return node;
}
function sparkline(snapshot) {
  const node = svg("svg", { viewBox: "0 0 68 26", class: "mk-spark", "aria-hidden": "true" });
  if (!snapshot) return node;
  const values = snapshot.candles.slice(-36).map((c) => c.close);
  const low = Math.min(...values),
    span = Math.max(...values) - low;
  const points = values.map(
    (v, i) => 2 + (i * 64) / (values.length - 1) + "," + (span ? 23 - (20 * (v - low)) / span : 13),
  );
  node.append(
    svg("polyline", { points: points.join(" "), class: values.at(-1) >= values[0] ? "good" : "bad" }),
  );
  return node;
}

// Use the same closed candles for the OHLC readout, wicks and volume bars.
// Time on the horizontal axis is the start of each interval, always in UTC.
function priceChart(snapshot, count, host) {
  const candles = snapshot.candles.slice(-count);
  const last = candles.length - 1;
  const stats = box("mk-stats");
  const chart = svg("svg", {
    class: "mk-chart",
    tabindex: 0,
    role: "slider",
    "aria-label": snapshot.pair + " candles, use the arrow keys to explore",
    "aria-valuemin": 1,
    "aria-valuemax": last + 1,
  });
  const guide = svg("line", { class: "mk-guide" });
  let selected = last;
  function inspect(index) {
    selected = Math.max(0, Math.min(last, index));
    const bar = candles[selected];
    const time = utc(bar.time * 1000);
    stats.replaceChildren(
      make("span", "mk-time", time),
      ...[
        ["O", bar.open],
        ["H", bar.high],
        ["L", bar.low],
        ["C", bar.close],
        ["Vol", bar.volume],
      ].map(([label, v]) =>
        make("span", "", label, " ", make("b", "", label === "Vol" ? compact.format(v) : price(v))),
      ),
    );
    chart.setAttribute("aria-valuenow", selected + 1);
    chart.setAttribute(
      "aria-valuetext",
      time +
        ", open " +
        price(bar.open) +
        ", high " +
        price(bar.high) +
        ", low " +
        price(bar.low) +
        ", close " +
        price(bar.close) +
        ", volume " +
        compact.format(bar.volume),
    );
    const x = left + (selected + 0.5) * step;
    guide.setAttribute("x1", x);
    guide.setAttribute("x2", x);
  }
  const left = 3;
  let step = 0;
  function draw() {
    const w = chart.clientWidth,
      h = chart.clientHeight;
    if (!w || !h) return;
    const right = w - 76,
      top = 15,
      bottom = h - 26,
      base = bottom - Math.round(h * 0.22);
    step = (right - left) / (last + 1);
    const low = Math.min(...candles.map((b) => b.low)),
      high = Math.max(...candles.map((b) => b.high));
    const padding = (high - low) * 0.04 || high * 0.01 || 1;
    const floor = Math.max(0, low - padding);
    const scale = high + padding - floor;
    const y = (v) => top + ((high + padding - v) * (base - top)) / scale;
    const mostVolume = Math.max(...candles.map((b) => b.volume));
    const parts = [];
    for (let i = 0; i <= 4; i++) {
      const value = floor + (scale * i) / 4;
      parts.push(
        svg("line", { class: "mk-grid", x1: left, x2: right, y1: y(value), y2: y(value) }),
        svg("text", { x: w - 2, y: y(value) + 4, "text-anchor": "end" }, price(value)),
      );
    }
    const ticks = w > 520 ? 5 : 3;
    for (let i = 0; i < ticks; i++) {
      const index = Math.round((i * last) / (ticks - 1));
      const x = left + (index + 0.5) * step;
      const time = new Date(candles[index].time * 1000).toISOString();
      const label = time.slice(5, 10) + (snapshot.interval === "1h" ? " " + time.slice(11, 16) : "");
      parts.push(
        svg("line", { class: "mk-grid", x1: x, x2: x, y1: top, y2: bottom }),
        svg(
          "text",
          { x: i === 0 ? left : x, y: h - 5, "text-anchor": i === 0 ? "start" : "middle" },
          label,
        ),
      );
    }
    const level = y(candles[last].close);
    parts.push(svg("line", { class: "mk-level", x1: left, x2: right, y1: level, y2: level }));
    const width = Math.max(0.7, step * 0.66);
    candles.forEach((bar, i) => {
      const x = left + (i + 0.5) * step;
      const color = bar.close >= bar.open ? "good" : "bad";
      const volume = mostVolume ? ((bottom - base - 10) * bar.volume) / mostVolume : 0;
      if (isGap(candles, i, snapshot.interval)) {
        const edge = x - step / 2;
        parts.push(svg("line", { class: "mk-gap", x1: edge, x2: edge, y1: top, y2: bottom }));
      }
      parts.push(
        svg("line", { x1: x, x2: x, y1: y(bar.high), y2: y(bar.low), class: "mk-wick " + color }),
        svg("rect", {
          x: x - width / 2,
          y: y(Math.max(bar.open, bar.close)),
          width,
          height: Math.max(1, Math.abs(y(bar.open) - y(bar.close))),
          class: "mk-candle " + color,
        }),
        svg("rect", {
          x: x - width / 2,
          y: bottom - volume,
          width,
          height: volume,
          class: "mk-volume " + color,
        }),
      );
    });
    parts.push(
      svg("text", { x: w - 2, y: base + 21, "text-anchor": "end" }, "Vol · " + snapshot.symbol),
      svg("text", { x: w - 2, y: bottom, "text-anchor": "end" }, "UTC"),
    );
    guide.setAttribute("y1", top);
    guide.setAttribute("y2", bottom);
    chart.replaceChildren(...parts, guide);
    inspect(selected);
  }
  chart.onpointermove = (e) => {
    if (step) inspect(Math.floor((e.clientX - chart.getBoundingClientRect().left - left) / step));
  };
  chart.onpointerleave = () => {
    if (!chart.matches(":focus")) inspect(last);
  };
  chart.onblur = () => inspect(last);
  chart.onkeydown = (e) => {
    const keys = { ArrowLeft: selected - 1, ArrowRight: selected + 1, Home: 0, End: last };
    if (!Object.hasOwn(keys, e.key)) return;
    e.preventDefault();
    inspect(keys[e.key]);
  };
  host.append(stats, chart);
  const resize = new ResizeObserver(draw);
  resize.observe(chart);
  return () => resize.disconnect();
}

function newSession() {
  return {
    watchlist: ["BTC", "ETH", "SOL"],
    symbol: "BTC",
    interval: "1h",
    source: "sample",
    threshold: 2,
    sample: new Map(),
    csv: new Map(),
    public: new Map(),
    notes: new Map(),
    warnings: [],
    count: 90,
  };
}
function panel(id) {
  return Object.assign(box("mk-tool"), { id });
}
function sections(root) {
  const head = box("mk-head"),
    controls = box("mk-controls"),
    status = box("mk-status");
  const chart = box("card mk-plot"),
    watch = box("card mk-watch"),
    signals = box("card mk-signals");
  const notes = box("card mk-notes");
  const scenario = panel("mk-scenario");
  const research = panel("mk-research");
  const practice = panel("mk-practice-view");
  const switcher = box("mk-head");
  const desk = panel("market-desk"),
    paper = panel("market-paper");
  const disclaimer = notice(DISCLAIMER, "shield", "warn mk-risk");
  status.setAttribute("role", "status");
  const explore = stack(
    head,
    controls,
    status,
    box("mk-grid-layout", chart, stack(watch, signals)),
    scenario,
    paper,
    make(
      "details",
      "mk-extra",
      make("summary", "", "Discuss the selected chart with individual roles"),
      stack(notes, desk),
    ),
  );
  root.replaceChildren(box("page stack mk-page", switcher, disclaimer, research, explore, practice));
  return {
    head,
    controls,
    status,
    chart,
    watch,
    signals,
    notes,
    desk,
    paper,
    switcher,
    research,
    explore,
    scenario,
    practice,
  };
}

export function initMarket(ctx) {
  const desk = initDesk(ctx),
    paper = initPaper(ctx),
    practice = initPractice(ctx);
  let view = "research";
  let currentSnapshot = null;
  const research = initResearch(ctx, desk, {
    defaults: () => ({
      symbols,
      watchlist: state.watchlist,
      interval: state.interval,
      threshold: state.threshold,
    }),
    visible: () => here() && view === "research",
    inspect: showResearchChart,
  });
  let state = newSession(),
    symbols = [],
    ui = null;
  let epoch = 0,
    disconnectChart = null,
    selectedQuote = null;
  let polling = null,
    timer = null,
    freshnessTimer = null,
    request = null,
    loading = false;
  const here = () => ctx.active() === "market";
  const allowed = () => ctx.state.markets && !ctx.state.locked && !ctx.state.isolated;
  const key = (symbol, interval = state.interval) => symbol + "-" + interval;
  const getQuote = (symbol) => state[state.source].get(key(symbol));

  // The user approves exactly one watchlist and interval per refresh session.
  // Navigating away cancels that permission, including any outstanding job.
  function cancelDataWork() {
    epoch++;
    clearTimeout(timer);
    clearTimeout(freshnessTimer);
    polling = null;
    loading = false;
    if (request) ctx.stop(request);
    request = null;
    if (!here()) {
      disconnectChart?.();
      disconnectChart = null;
    }
  }
  function clearSession() {
    cancelDataWork();
    research.clear();
    view = "research";
    currentSnapshot = null;
    disconnectChart?.();
    disconnectChart = null;
    state.notes.clear();
    state = newSession();
    selectedQuote = null;
    ui = null;
    ctx.root.replaceChildren();
    desk.clearSession();
    paper.clearSession();
    practice.clearSession();
  }
  async function open(mode) {
    if (research.busy && view === "research") return;
    cancelDataWork();
    // Provider choices and permission switches can change on other screens.
    selectedQuote = null;
    const current = epoch;
    if (!symbols.length) {
      try {
        const data = await ctx.api("market-symbols");
        if (current !== epoch || !here()) return;
        symbols = data.symbols;
      } catch (e) {
        if (current === epoch && here())
          ctx.root.replaceChildren(stack(notice(e.message), btn("Try again", "refresh", open)));
        return;
      }
    }
    if (!ui) ui = sections(ctx.root);
    await show(mode === "research" ? "research" : view);
  }
  async function show(next) {
    if (!here()) return;
    if (view === next && (research.busy || desk.busy)) return;
    if (view !== next && (research.busy || desk.busy))
      return toast("Stop or finish the discussion first.");
    cancelDataWork();
    disconnectChart?.();
    disconnectChart = null;
    selectedQuote = null;
    view = next;
    const choose = group(
      [
        ["research", "Research team", "committee"],
        ["explore", "Charts & journal", "chart"],
        ["practice", "Practice", "play"],
      ],
      view,
      show,
    );
    ["mk-team", "mk-explore", "mk-practice"].forEach((id, i) => (choose.children[i].id = id));
    ui.switcher.replaceChildren(
      box("mk-heading", make("h2", "", "Market research"), chip("Paper only")),
      choose,
    );
    ui.explore.hidden = next !== "explore";
    ui.research.hidden = next !== "research";
    ui.practice.hidden = next !== "practice";
    ctx.root.scrollTop = 0;
    if (next === "research") {
      desk.leave();
      return research.open(ui.research);
    }
    research.leave();
    if (next === "practice") {
      desk.leave();
      return ui.practice.replaceChildren(practice.render());
    }
    await loadSource({ keepWarnings: true });
  }
  async function showResearchChart(round, symbol, scenario = null) {
    if (!here() || research.busy || desk.busy) return;
    const { plan, evidence } = round;
    if (!evidence?.snapshots.some((item) => item.symbol === symbol)) return;
    state.source = plan.demo ? "sample" : "public";
    state.watchlist = evidence.snapshots.map((item) => item.symbol);
    state.symbol = symbol;
    state.interval = plan.interval;
    state.threshold = plan.threshold;
    state.warnings = [];
    storeData(evidence, state.source);
    await show("explore");
    if (scenario && here() && view === "explore" && currentSnapshot?.symbol === symbol)
      paper.reviewScenario(currentSnapshot, scenario);
  }
  async function loadSource({ keepWarnings = false } = {}) {
    cancelDataWork();
    // Navigation keeps the current snapshot's warnings. Choosing another
    // source, interval or watchlist starts a different view of the data.
    if (!keepWarnings) state.warnings = [];
    const current = epoch;
    if (state.source === "sample") {
      loading = true;
      paintControls();
      try {
        for (const symbol of state.watchlist) {
          if (getQuote(symbol)) continue;
          const data = await ctx.api("market-sample", { symbol, interval: state.interval });
          if (current !== epoch || !here()) return;
          storeData(data, "sample");
        }
      } catch (e) {
        if (current !== epoch || !here()) return;
        state.warnings.push(e.message);
      }
      loading = false;
    }
    if (here()) paint();
  }
  function storeData(data, source) {
    const loadedAt = Date.now();
    for (const quote of data.snapshots) {
      const id = key(quote.symbol, quote.interval);
      state[source].set(id, { ...quote, loadedAt, sentiment: data.sentiment || null });
    }
    for (const { symbol, message } of data.errors) {
      const id = key(symbol);
      const previous = state[source].get(id);
      if (previous) state[source].set(id, { ...previous, stale: true });
      state.warnings.push(symbol + " · " + message);
    }
    state.warnings.push(...data.warnings);
  }
  function chooseSource(source) {
    if (source === state.source) return;
    state.source = source;
    return loadSource();
  }
  function chooseInterval(interval) {
    if (interval === state.interval) return;
    state.interval = interval;
    return loadSource();
  }
  function editWatchlist() {
    const choices = box("mk-choices");
    const checked = [];
    for (const symbol of symbols) {
      const check = input("", symbol, "checkbox");
      check.checked = state.watchlist.includes(symbol);
      checked.push(check);
      choices.append(make("label", "mk-choice", check, symbol + " / USD"));
    }
    const threshold = numberField(state.threshold, 1, 100, 0.1);
    threshold.id = "mk-threshold";
    const save = commitButton("Apply", "check", async () => {
      const watchlist = checked.filter((c) => c.checked).map((c) => c.value);
      if (!watchlist.length || watchlist.length > 6) return toast("Choose between one and six assets.");
      if (!threshold.reportValidity()) return;
      state.threshold = threshold.valueAsNumber;
      state.watchlist = watchlist;
      if (!watchlist.includes(state.symbol)) state.symbol = watchlist[0];
      closeModal();
      await loadSource();
    });
    modal(
      "Edit watchlist",
      stack(
        hint("Choose up to six assets for this session. Applying changes stops automatic refresh."),
        choices,
        field("Volume alert threshold (×)", threshold),
        hint(
          "An alert appears in this view when the latest completed volume is at least this multiple of the previous 20 bars’ average.",
        ),
      ),
      [btn("Cancel", null, closeModal), save],
    );
  }
  function csvDialog() {
    const symbol = select(state.watchlist, state.symbol);
    const interval = select(INTERVALS, state.interval);
    const text = editArea("", "time,open,high,low,close,volume", 131072, 7);
    text.id = "mk-csv-text";
    const file = Object.assign(input("", "", "file"), { accept: ".csv,text/csv", hidden: true });
    let reading = false;
    const load = commitButton("Load chart", "chart", async () => {
      if (reading) return toast("Wait for the file to finish loading.");
      if (!text.value.trim()) return toast("Choose a CSV file or paste its contents.");
      if (new TextEncoder().encode(text.value).byteLength > 65536)
        return toast("Choose a CSV up to 64 KiB.");
      const payload = { symbol: symbol.value, interval: interval.value, text: text.value };
      const data = await ctx.api("market-csv", payload);
      if (!load.isConnected || !load.closest("dialog")?.open || !here()) return;
      if (
        payload.symbol !== symbol.value ||
        payload.interval !== interval.value ||
        payload.text !== text.value
      )
        return toast("The inputs changed. Check the CSV and load it again.");
      cancelDataWork();
      state.warnings = [];
      state.symbol = symbol.value;
      state.interval = interval.value;
      state.source = "csv";
      storeData(data, "csv");
      closeModal();
      paint();
    });
    const choose = btn("Choose CSV", "folder", () => file.click());
    file.onchange = async () => {
      const picked = file.files[0];
      if (!picked) return;
      file.value = "";
      if (picked.size > 65536) return toast("Choose a UTF-8 file up to 64 KiB.");
      reading = true;
      text.disabled = choose.disabled = true;
      try {
        const bytes = await picked.arrayBuffer();
        text.value = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
      } catch {
        if (file.isConnected) toast("Couldn’t read this file. Try a UTF-8 CSV.");
      } finally {
        reading = false;
        text.disabled = choose.disabled = false;
      }
    };
    modal(
      "Local price history",
      stack(
        box("pair", field("Asset", symbol), field("Interval", interval)),
        hint(
          "Use 21–300 completed bars in UTC with this header. Times can be Unix seconds or ISO 8601 dates with a timezone.",
        ),
        make("code", "", "time,open,high,low,close,volume"),
        file,
        choose,
        field("CSV contents", text),
        hint(
          "64 KiB maximum. Loading replaces the session’s CSV for this asset and interval. The file stays on this device.",
        ),
      ),
      [btn("Cancel", null, closeModal), load],
      "wide",
    );
  }

  function refreshDialog() {
    if (!allowed()) {
      const help = ctx.state.locked
        ? "This session blocks public data. You can explore the synthetic example or load a CSV offline."
        : "Enable market data in Privacy & keys to request public prices. You can use a local CSV at any time.";
      modal("Market access is off", notice(help, "shield"), [
        btn("Close", null, closeModal),
        btn("Privacy & keys", "shield", () => ctx.go("privacy"), "primary"),
      ]);
      return;
    }
    const frequency = select([
      ["0", "Once"],
      ["5", "Every 5 minutes"],
      ["15", "Every 15 minutes"],
      ["60", "Hourly"],
    ]);
    frequency.id = "mk-frequency";
    const index = input("", "", "checkbox");
    index.id = "mk-index";
    const assets = [...state.watchlist],
      interval = state.interval;
    const go = btn(
      "Refresh once",
      "refresh",
      () => {
        if (!allowed() || !here()) return closeModal();
        const minutes = Number(frequency.value);
        const options = { symbols: assets, interval, sentiment: index.checked, confirm: true };
        closeModal();
        cancelDataWork();
        if (minutes) polling = { options, minutes };
        return fetchPrices(options);
      },
      "primary",
    );
    frequency.onchange = () => {
      go.lastChild.textContent = frequency.value === "0" ? "Refresh once" : "Start refresh";
    };
    modal(
      "Refresh public prices",
      stack(
        heading(assets.map((symbol) => symbol + "-USD").join(" · ")),
        hint(
          "Coinbase Exchange receives these pairs, a " +
            interval +
            " interval and a time range. Services can see your IP address.",
        ),
        make("label", "mk-choice", index, "Include the crypto Fear & Greed Index from Alternative.me"),
        field("Refresh frequency", frequency),
        hint(
          "Keep this view open to refresh. Changing the source, interval or watchlist stops refresh. The desktop also turns off access after 30 minutes of inactivity.",
        ),
        notice("Refresh sends no notes or CSV and starts no AI requests or trades.", "shield"),
      ),
      [btn("Cancel", null, closeModal), go],
    );
  }
  function stopPrices() {
    cancelDataWork();
    paint();
  }
  function poll() {
    if (!polling || !here() || !allowed()) return cancelDataWork();
    // Leave any draft being edited and any open decision dialog undisturbed.
    if (
      document.hidden ||
      document.querySelector("dialog[open]") ||
      (ui.desk.contains(document.activeElement) &&
        document.activeElement.matches("input,select,textarea,[contenteditable=true]"))
    ) {
      timer = setTimeout(poll, 30000);
      return;
    }
    return fetchPrices(polling.options);
  }
  async function fetchPrices(options) {
    if (request || !here() || !allowed()) return;
    const current = epoch;
    request = {};
    paintControls();
    try {
      const data = await ctx.job("market-fetch", options, request);
      if (current !== epoch || !here() || !allowed()) return;
      state.source = "public";
      state.warnings = [];
      storeData(data, "public");
      if (!data.snapshots.length) polling = null;
    } catch (e) {
      if (current !== epoch || !here()) return;
      polling = null;
      state.warnings = [e.message];
    } finally {
      if (current === epoch) {
        request = null;
        if (here()) paint();
        if (polling && here() && allowed()) timer = setTimeout(poll, polling.minutes * 60000);
      }
    }
  }
  function paintControls() {
    const csv = btn("Load CSV", "file", csvDialog);
    const refresh =
      request || polling
        ? btn("Stop refresh", "stop", stopPrices, "secondary")
        : btn("Refresh data", allowed() ? "refresh" : "lock", refreshDialog, "primary");
    csv.id = "mk-csv";
    refresh.id = "mk-refresh";
    csv.disabled = loading || !!request;
    refresh.disabled = loading;
    const title = box("mk-heading", heading("Price history"));
    ui.head.replaceChildren(title, row(csv, refresh));
    const sources = group(SOURCES, state.source, chooseSource);
    sources.classList.add("mk-sources");
    const cadence = group(INTERVALS, state.interval, chooseInterval);
    cadence.classList.add("mk-intervals");
    const refreshText = loading
      ? "Loading example…"
      : request
        ? "Requesting Coinbase prices…"
        : polling
          ? "Refreshing every " + polling.minutes + " min"
          : "Auto-refresh off";
    const live = box("mk-liveness", refreshText);
    if (polling || request) live.classList.add("good");
    ui.controls.replaceChildren(sources, live, cadence);
    ui.status.replaceChildren(...state.warnings.map((message) => hint(message)));
    ui.status.hidden = state.warnings.length === 0;
  }
  function paintWatchlist() {
    const rows = state.watchlist.map((symbol) => {
      const snapshot = getQuote(symbol);
      const chooseAsset = btn(
        "",
        null,
        () => {
          if (symbol === state.symbol) return;
          state.symbol = symbol;
          paint();
        },
        "mk-asset",
      );
      chooseAsset.setAttribute("aria-pressed", String(state.symbol === symbol));
      chooseAsset.dataset.symbol = symbol;
      const alert = snapshot?.volumeRatio >= state.threshold;
      const status = !snapshot ? "No data" : isStale(snapshot) ? "Stale" : alert ? "Volume ↑" : "USD";
      chooseAsset.append(
        box("mk-name", make("b", "", symbol), make("small", alert ? "warn" : "", status)),
        sparkline(snapshot),
        box("mk-price", make("b", "", price(snapshot?.close)), change(snapshot)),
      );
      if (snapshot) chooseAsset.title = snapshot.source + " · " + utc(snapshot.asOf);
      return chooseAsset;
    });
    ui.watch.replaceChildren(
      row(heading("Watchlist"), tool("Edit watchlist", "sliders", editWatchlist)),
      ...rows,
    );
  }
  function paintSignals(quote) {
    const high = Number.isFinite(quote?.volumeRatio) && quote.volumeRatio >= state.threshold;
    const threshold = btn("≥ " + state.threshold + "×", "sliders", editWatchlist, "subtle");
    threshold.title = "Edit volume alert";
    const title = row(heading("Volume alert"), threshold);
    const badge = high
      ? chip(quote.synthetic ? "Example alert" : isStale(quote) ? "Historical" : "Threshold met", "warn")
      : null;
    const summary = box(
      "mk-ratio",
      make("strong", high ? "warn" : "", ratio(quote?.volumeRatio)),
      badge,
    );
    const meter = make("progress");
    meter.max = state.threshold;
    meter.value = Math.min(state.threshold, quote?.volumeRatio || 0);
    meter.setAttribute("aria-label", "Volume relative to alert threshold");
    meter.hidden = !Number.isFinite(quote?.volumeRatio);
    const help = Number.isFinite(quote?.volumeRatio)
      ? "Last completed bar vs. the average of the previous 20."
      : "Requires 21 consecutive bars and nonzero prior volume.";
    ui.signals.replaceChildren(title, summary, meter, hint(help));
    const index = quote?.sentiment;
    if (index)
      ui.signals.append(
        make("hr"),
        heading("Crypto Fear & Greed Index"),
        row(make("strong", "", index.value + " / 100"), chip(index.label)),
        hint(index.source + " · " + utc(index.asOf) + (index.stale ? " · Stale" : "")),
      );
  }

  function paintChart(quote) {
    disconnectChart?.();
    disconnectChart = null;
    if (!quote) {
      const isCSV = state.source === "csv";
      const message = isCSV
        ? "Choose a file or paste price history to chart completed candles."
        : state.source === "sample"
          ? "This synthetic example is unavailable."
          : "Select Refresh data to review a public price request.";
      const action = isCSV
        ? btn("Load CSV", "file", csvDialog)
        : state.source === "sample"
          ? btn("Try again", "refresh", loadSource)
          : btn("Refresh data", "refresh", refreshDialog);
      action.disabled = !!request;
      ui.chart.replaceChildren(
        box("empty", heading(state.symbol + "-USD · " + state.interval), hint(message), action),
      );
      return;
    }
    const pair = box(
      "mk-pair",
      heading(quote.pair),
      chip(quote.source, quote.synthetic ? "warn" : ""),
      isStale(quote) ? chip("Stale", "warn") : null,
    );
    const bars = quote.candles.length;
    const choices = [24, 48].filter((n) => n < bars).map((n) => [n, String(n)]);
    choices.push([90, "All " + bars]);
    const range = group(choices, state.count >= bars ? 90 : state.count, (value) => {
      state.count = value;
      paintChart(quote);
    });
    range.classList.add("mk-range");
    range.setAttribute("aria-label", "Number of candles");
    const summary = box(
      "mk-quote",
      make("strong", "", price(quote.close)),
      change(quote),
      hint(quote.interval),
    );
    const gaps = quote.candles
      .slice(-state.count)
      .some((_, i, series) => isGap(series, i, quote.interval));
    const meta = box(
      "mk-meta",
      hint("Last close · " + utc(quote.asOf)),
      gaps ? chip("Time gaps", "warn") : null,
      hint(quote.synthetic ? "Synthetic prices for practice" : "Loaded · " + utc(quote.loadedAt)),
    );
    ui.chart.replaceChildren(box("mk-plot-head", box("mk-summary", pair, summary), range));
    disconnectChart = priceChart(quote, state.count, ui.chart);
    ui.chart.append(meta);
  }
  function paintNotes() {
    const symbol = state.symbol;
    if (ui.notes.dataset.symbol === symbol) return;
    ui.notes.dataset.symbol = symbol;
    const text = editArea(
      state.notes.get(symbol) || "",
      "Optional context for a manual role discussion…",
      2000,
      2,
    );
    text.id = "mk-headlines";
    text.oninput = () => state.notes.set(symbol, text.value);
    const jump = (name, target, icon) =>
      btn(name, icon, () => target.scrollIntoView({ block: "start" }), "subtle");
    ui.notes.replaceChildren(
      box(
        "mk-notes-head",
        heading("Headlines · " + symbol),
        row(jump("Discussion", ui.desk, "bubble"), jump("Paper trades", ui.paper, "stack")),
      ),
      text,
      hint(
        "Optional context for the discussion. Kept in this session per asset. Include only what you want the selected models to see.",
      ),
    );
    text.setAttribute("aria-label", "Headlines and notes for " + symbol);
  }
  // Mark old bars even if a user leaves a static chart open. This timer never
  // contacts a service and never changes a draft or closes a dialog.
  function updateFreshness() {
    clearTimeout(freshnessTimer);
    const quotes = state.watchlist.map(getQuote).filter((q) => q && !q.synthetic && !isStale(q));
    if (!quotes.length) return;
    const next = Math.min(...quotes.map((q) => Date.parse(q.asOf) + intervalMs(q.interval)));
    freshnessTimer = setTimeout(
      () => {
        if (!here()) return;
        paintWatchlist();
        paintChart(getQuote(state.symbol));
        paintSignals(getQuote(state.symbol));
        paintScenario();
        paper.refreshMarks();
        updateFreshness();
      },
      Math.max(100, next - Date.now() + 50),
    );
  }
  function paintScenario() {
    const snapshot = currentSnapshot;
    ui.scenario.hidden = !snapshot;
    ui.scenario.replaceChildren();
    if (snapshot)
      ui.scenario.append(scenarioCard(snapshot, (scenario) => paper.reviewScenario(snapshot, scenario)));
  }
  function paint() {
    paintControls();
    const symbol = state.symbol,
      quote = getQuote(symbol);
    paintWatchlist();
    paintChart(quote);
    paintSignals(quote);
    paintNotes();
    updateFreshness();
    // Keep drafts and the results of earlier discussions intact when a poll
    // brings back exactly the same bars. Notes always refer to this asset.
    const signature = JSON.stringify([
      symbol,
      state.source,
      state.interval,
      state.threshold,
      quote?.candles,
      quote?.sentiment,
      quote && isStale(quote),
    ]);
    if (signature === selectedQuote) return;
    selectedQuote = signature;
    const notes = state.notes;
    const snapshot = quote
      ? {
          ...quote,
          volumeAlertRatio: state.threshold,
          get stale() {
            return isStale(quote);
          },
          get headlines() {
            return notes.get(symbol)?.trim() || "";
          },
        }
      : null;
    currentSnapshot = snapshot;
    ui.desk.replaceChildren(desk.render(snapshot, symbol));
    ui.paper.replaceChildren(paper.render(snapshot, symbol));
    paintScenario();
  }
  return {
    open,
    clearSession,
    draftInfo: () => ({ text: research.question, busy: research.busy || desk.busy }),
    endRefresh() {
      if (!here()) {
        research.leave();
        desk.leave();
        cancelDataWork();
      } else {
        research.checkPermissions();
        if (polling || request) stopPrices();
      }
    },
  };
}
