// Session counters and a bounded timeline. No prompts, outputs, attachments or
// request objects are retained. No account, network or storage access here.
import {
  box,
  make,
  btn,
  field,
  format,
  group,
  heading,
  hint,
  input,
  modal,
  closeModal,
  confirmAction,
  para,
  requireValid,
  spacer,
  stack,
} from "./kit.js";
import { icon } from "./icons.js";

const modes = {
  chat: ["Chat", "bubble"],
  image: ["Image", "image"],
  speech: ["Speech", "wave"],
  audio: ["Audio", "audio"],
  video: ["Video", "video"],
};
const statuses = { done: "Completed", error: "Failed", cancelled: "Cancelled" };
const historyLimit = 128;
const fmt = new Intl.NumberFormat("en-US").format;
const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 4,
}).format;
const clock = new Intl.DateTimeFormat(undefined, {
  hour: "numeric",
  minute: "2-digit",
  second: "2-digit",
}).format;
const dollars = (n) => (n > 0 && n < 0.0001 ? "<$0.0001" : money(n));
const valid = (n) => Number.isSafeInteger(n) && n >= 0;
const bytes = (n) => (valid(n) ? format(n) : "Unknown");
const amount = (n, label) => fmt(n) + " " + label + (n === 1 ? "" : "s");
const duration = (ms) => {
  if (ms < 1000) return ms + " ms";
  if (ms < 60000) return Math.round(ms / 100) / 10 + " s";
  const seconds = Math.round(ms / 1000);
  return Math.floor(seconds / 60) + "m " + (seconds % 60) + "s";
};
const text = (...items) => make("span", "us-muted", ...items);
const strong = (...items) => make("strong", "", ...items);
const panel = (classes, ...items) => box("us-panel " + classes, ...items);
const head = (name, aside = null) => box("us-head", heading(name), aside);
const detail = (main, sub) => box("us-detail", strong(main), text(sub));
const glyph = (name, style = "") => box("us-glyph " + style, icon(name, 17));
const kindLabel = (local) => (local ? "Local" : "Cloud");

// Only use display labels. Ignore arbitrary strings, paths, URLs and opaque IDs.
// An ordinary repository/model tag may contribute the final model component.
function modelLabel(raw) {
  const fallback = "Default model";
  if (typeof raw !== "string" || raw.length > 180) return fallback;
  const name = raw.trim();
  if (!/^(?:[a-z0-9_.-]+\/)?[a-z0-9][a-z0-9_ .():+-]*$/i.test(name)) return fallback;
  const label = name.split("/").at(-1);
  if (/^(?:sk-|hf_|AIza|bearer\b)|[a-f0-9]{32}/i.test(label)) return fallback;
  return label;
}

function emptyTotals() {
  return {
    done: 0,
    error: 0,
    cancelled: 0,
    media: 0,
    input: 0,
    output: 0,
    approxIn: 0,
    approxOut: 0,
    missing: 0,
  };
}
function tally(total, event) {
  total[event.status]++;
  if (event.mode !== "chat") {
    if (event.status === "done") total.media++;
    return;
  }
  if (!event.input && !event.output && event.status === "done") total.missing++;
  total[event.estimated ? "approxIn" : "input"] += event.input;
  total[event.estimated ? "approxOut" : "output"] += event.output;
}
const requests = (t) => t.done + t.error + t.cancelled;
const reported = (t) => t.input + t.output;
const estimated = (t) => t.approxIn + t.approxOut;
const tokens = (t) => reported(t) + estimated(t);
const costs = (t, rate) =>
  ((t.input + t.approxIn) * rate.input + (t.output + t.approxOut) * rate.output) / 1e6;

function summary(t) {
  function stat(statIcon, label, value, note, style) {
    return box(
      "us-stat " + style,
      box("us-label", icon(statIcon, 16), label),
      box("us-value", fmt(value)),
      text(note),
    );
  }
  return panel(
    "us-stats",
    stat("send", "Requests", requests(t), amount(t.done, "completed request"), "us-local"),
    stat(
      "stack",
      "Reported tokens",
      reported(t),
      fmt(t.input) + " in · " + fmt(t.output) + " out",
      "us-cloud",
    ),
    stat(
      "wave",
      "Estimated tokens",
      estimated(t),
      fmt(t.approxIn) + " in · " + fmt(t.approxOut) + " out",
      "us-est",
    ),
    stat("shapes", "Media created", t.media, "Image, video and audio", "us-media"),
  );
}

function ring(share, main, label) {
  const r = box("us-ring", box("us-center", strong(main), text(label)));
  if (share !== null) r.style.setProperty("--fill", share * 100 + "%");
  else r.classList.add("us-no-data");
  return r;
}
function split(total, local) {
  const cloud = total - local;
  const percent = (n) => (total ? Math.round((n * 1000) / total) / 10 + "%" : "—");
  const legend = (n, label, cls) => box("us-key " + cls, box("us-dot"), label, spacer(), strong(fmt(n)));
  return panel(
    "us-split",
    head("Request mix"),
    box(
      "us-balance",
      ring(total ? local / total : null, percent(local), "Local"),
      box("us-legend", legend(local, "Local", "us-local"), legend(cloud, "Cloud", "us-cloud")),
    ),
    text("Each model in a comparison counts separately."),
  );
}

// Each bar represents one finished request. This avoids interpolating activity
// during gaps when the app was idle or a provider did not return token counts.
function timeline(events, metric, update) {
  const samples = events.slice(-24);
  const time = metric === "duration";
  const options = group(
    [
      ["duration", "Time"],
      ["tokens", "Tokens"],
    ],
    metric,
    update,
  );
  options.setAttribute("aria-label", "Chart metric");
  const chart = panel("us-chart", head("Model activity", options));
  if (!samples.length) {
    chart.append(
      box(
        "us-blank",
        glyph("chart"),
        strong("No requests yet"),
        text("Send a message or create media to start the timeline."),
      ),
    );
    return chart;
  }
  const values = samples.map((e) => (time ? e.duration : e.input + e.output));
  const peak = Math.max(...values);
  const valueText = (n, i) =>
    time ? duration(n) : n ? (samples[i].estimated ? "≈" : "") + fmt(n) : "—";
  const bars = box("us-bars");
  bars.setAttribute("role", "group");
  bars.setAttribute("aria-label", "Last " + amount(samples.length, "request") + ", oldest first");
  const caption = box("us-caption");
  const describe = (i) => {
    const e = samples[i];
    const style = e.local ? "us-local" : "us-cloud";
    const value = valueText(values[i], i);
    const label = e.provider + " · " + e.model;
    const info = time ? value : value === "—" ? "Uncounted" : value + " tokens";
    caption.replaceChildren(
      box("us-dot " + style),
      text(clock(e.ended)),
      make("span", "us-model", label),
      strong(info),
    );
    caption.title = label + " · " + statuses[e.status];
    bars.querySelector(".us-current")?.classList.remove("us-current");
    bars.children[i]?.classList.add("us-current");
  };
  samples.forEach((e, i) => {
    const column = make("div", "us-column " + (e.local ? "us-local" : "us-cloud"));
    column.tabIndex = 0;
    column.setAttribute("role", "img");
    const unit = time
      ? valueText(values[i], i)
      : values[i]
        ? valueText(values[i], i) + " tokens"
        : "No token count";
    column.title = [
      clock(e.ended),
      e.provider,
      e.model,
      modes[e.mode][0],
      statuses[e.status],
      unit,
    ].join(" · ");
    column.setAttribute("aria-label", column.title);
    const h = peak && values[i] ? values[i] / peak : 0;
    const fill = box("us-fill");
    fill.style.height = 100 * h + "%";
    if (!h) fill.classList.add("us-blank-bar");
    column.append(fill);
    column.onfocus = column.onmouseenter = () => describe(i);
    column.onkeydown = (ev) => {
      const next = { ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: samples.length - 1 }[ev.key];
      if (typeof next !== "number") return;
      ev.preventDefault();
      bars.children[next]?.focus();
    };
    bars.append(column);
  });
  describe(samples.length - 1);
  const axis = box("us-axis", text(time ? duration(peak) : peak ? fmt(peak) : "—"), text("0"));
  chart.append(box("us-plot", axis, bars), caption);
  return chart;
}

function pricing(provider, rate, save) {
  function priceInput(value, name) {
    const rateInput = input("USD", value ?? "", "number");
    Object.assign(rateInput, { required: true, min: 0, max: 1000000, step: "any", name });
    return rateInput;
  }
  const incoming = priceInput(rate?.input, "usageInputRate");
  const outgoing = priceInput(rate?.output, "usageOutputRate");
  const accept = btn(
    "Apply rates",
    "check",
    () => {
      if (!requireValid(incoming, outgoing)) return;
      save({ input: incoming.valueAsNumber, output: outgoing.valueAsNumber });
      closeModal();
    },
    "primary",
  );
  const remove = rate
    ? btn(
        "Remove rates",
        "trash",
        () => {
          save(null);
          closeModal();
        },
        "danger",
      )
    : null;
  modal(
    provider + " chat rates",
    stack(
      para(
        "Enter your own USD prices per million tokens. Both rates apply to every " +
          provider +
          " chat in this session.",
      ),
      box("pair", field("Input · USD", incoming), field("Output · USD", outgoing)),
      hint(
        "This estimate includes approximate tokens. It excludes media, discounts, caching, taxes and other billing rules. Rates disappear when the session clears.",
      ),
    ),
    [remove, spacer(), btn("Cancel", null, closeModal), accept].filter(Boolean),
  );
  incoming.focus();
}

function providers(rows, rates, edit) {
  const panelEl = panel("us-providers", head("Providers", text("This session")));
  if (!rows.length) {
    panelEl.append(
      text("Provider totals and optional cloud chat rates appear after your first request."),
    );
    return panelEl;
  }
  let total = 0,
    priced = 0,
    eligible = 0,
    missing = 0;
  const list = box("us-provider-list");
  for (const r of rows) {
    const rate = rates.get(r.provider);
    const scope = kindLabel(r.local);
    const badge = glyph(r.local ? "cube" : "cloud", r.local ? "us-local" : "us-cloud");
    const status = [r.done + " completed", r.error + " failed", r.cancelled + " cancelled"].join(" · ");
    const info = box(
      "us-identity",
      badge,
      detail(r.provider, scope + " · " + amount(requests(r), "request")),
    );
    const incoming = fmt(r.input + r.approxIn) + " in";
    const outgoing = fmt(r.output + r.approxOut) + " out";
    const volume = tokens(r)
      ? detail(
          incoming + " · " + outgoing,
          fmt(reported(r)) + " reported · " + fmt(estimated(r)) + " est.",
        )
      : text("No token count");
    let price = text(r.local ? "On device" : "No chat tokens");
    if (!r.local && tokens(r)) {
      eligible++;
      if (rate) {
        total += costs(r, rate);
        priced++;
      }
      const action = btn(rate ? "Edit rates" : "Set rates", null, () => edit(r.provider), "us-edit");
      action.setAttribute("aria-label", (rate ? "Edit" : "Set") + " " + r.provider + " chat rates");
      price = box("us-rate", rate ? strong(dollars(costs(r, rate))) : null, action);
    }
    missing += r.missing;
    list.append(
      box("us-provider", info, detail(amount(r.media, "media result"), status), volume, price),
    );
  }
  panelEl.append(list);
  if (eligible) {
    const label = priced ? dollars(total) : "—";
    const note =
      (priced ? priced + " of " + eligible + " cloud providers priced." : "Set your rates above.") +
      " Includes estimated chat tokens. Media charges are excluded.";
    panelEl.append(box("us-cost", detail("Estimated chat cost · USD", note), strong(label)));
  }
  if (missing) panelEl.append(text("No token data for " + amount(missing, "completed chat") + "."));
  return panelEl;
}

function recent(events) {
  const log = panel("us-recent");
  if (!events.length) return null;
  const list = box("us-events");
  const count = text();
  const more = btn("Show more", "down", () => append(), "us-edit");
  let shown = 0;
  function append() {
    for (let i = shown; i < Math.min(shown + 8, events.length); i++) {
      const e = events[events.length - 1 - i];
      const [mode, symbol] = modes[e.mode];
      const at = make("span", "us-time", clock(e.ended));
      at.title = new Date(e.ended).toLocaleString();
      const model = make("strong", "us-model", e.model);
      model.title = e.model;
      const identity = box(
        "us-identity",
        glyph(symbol, e.local ? "us-local" : "us-cloud"),
        box("us-detail", model, text(e.provider + " · " + mode)),
      );
      const stats =
        e.input || e.output
          ? detail(
              fmt(e.input) + " in · " + fmt(e.output) + " out",
              e.estimated ? "Estimated" : "Reported",
            )
          : text("—");
      const status = make("span", "us-outcome us-" + e.status, statuses[e.status]);
      list.append(box("us-event", at, identity, stats, text(duration(e.duration)), status));
      more.hidden = i === events.length - 1;
    }
    shown = list.children.length;
    count.textContent = shown + " of " + amount(events.length, "request");
  }
  append();
  log.append(head("Recent requests", count), list, more);
  return log;
}

function machine(hw) {
  const total = valid(hw.ram) && hw.ram > 0 ? hw.ram : null;
  const free = valid(hw.available) && (!total || hw.available <= total) ? hw.available : null;
  const share = total && free !== null ? free / total : null;
  const cpu = hw.cpu || "Processor unavailable";
  const info = [hw.os, hw.arch, hw.cores ? amount(hw.cores, "logical core") : ""]
    .filter(Boolean)
    .join(" · ");
  const machineSummary = panel("us-machine-summary", glyph("chip", "us-local"), detail(cpu, info));
  const memory = panel(
    "us-memory",
    head("System memory", text("RAM")),
    box(
      "us-balance",
      ring(share, share === null ? "—" : Math.round(100 * share) + "%", "Available"),
      box("us-legend", detail(bytes(free), "Available"), detail(bytes(total), "Total memory")),
    ),
  );
  const disk = panel(
    "us-disk",
    head("Model storage", glyph("folder", "us-cloud")),
    box("us-disk-value", bytes(hw.disk)),
    strong("Free disk space"),
    text("Available on the drive that contains the model library."),
  );
  const gpus = panel("us-gpus", head("Graphics", glyph("monitor", "us-est")));
  if (!hw.gpus?.length) gpus.append(text("No GPU details are available from this system."));
  else
    for (const gpu of hw.gpus) {
      const description = gpu.unified
        ? "Shares system memory"
        : valid(gpu.vram)
          ? [valid(gpu.free) ? bytes(gpu.free) + " available" : null, bytes(gpu.vram) + " VRAM"]
              .filter(Boolean)
              .join(" · ")
          : "VRAM unavailable";
      const item = detail(gpu.name || "Graphics processor", description);
      if (!gpu.unified && gpu.vram > 0 && valid(gpu.free) && gpu.free <= gpu.vram) {
        const progress = make("progress", "us-vram");
        progress.max = gpu.vram;
        progress.value = gpu.free;
        progress.setAttribute("aria-label", "Available graphics memory");
        item.append(progress);
      }
      gpus.append(item);
    }
  const runtime = panel(
    "us-engines",
    head("Local engines", glyph("cube", "us-media")),
    detail("llama.cpp", hw.llama_server ? "Chat engine detected" : "Chat engine unavailable"),
    detail(
      "sd-cli",
      hw.sd_cpu
        ? "Image engine · CPU"
        : hw.sd_cli
          ? "Image engine detected"
          : "Image engine unavailable",
    ),
  );
  return box(
    "us-stage",
    machineSummary,
    box("us-hardware", memory, disk, gpus, runtime),
    box(
      "us-foot",
      icon("clock", 15),
      text(
        "Read at " +
          clock(Date.now()) +
          ". Values reflect the whole machine. GPU readings may be cached for 10 seconds.",
      ),
    ),
  );
}

export function initUsage(ctx) {
  let totals = emptyTotals(),
    local = 0;
  const events = [],
    byProvider = new Map(),
    rates = new Map();
  let tab = "session",
    metric = "duration";
  const visible = () => ctx.active() === "usage" && !ctx.root.hidden;

  function getRate(provider) {
    const rate = rates.get(provider);
    return rate ? { ...rate } : null;
  }

  function setRate(provider, rate) {
    if (rate === null) rates.delete(provider);
    else {
      const { input: inputRate, output } = rate;
      if (![inputRate, output].every((n) => Number.isFinite(n) && n >= 0 && n <= 1e6))
        throw Error("Enter valid input and output prices per million tokens.");
      rates.set(provider, { input: inputRate, output });
    }
    if (visible()) open();
  }

  function edit(provider) {
    pricing(provider, getRate(provider), (rate) => setRate(provider, rate));
  }

  function session() {
    const main = box("us-stage", summary(totals));
    const charts = box("us-charts");
    function update(choice) {
      metric = choice;
      charts.firstElementChild.replaceWith(timeline(events, metric, update));
      charts.querySelector(".tabs [aria-pressed=true]").focus({ preventScroll: true });
    }
    charts.append(timeline(events, metric, update), split(requests(totals), local));
    const rows = [...byProvider.values()].sort((a, b) => requests(b) - requests(a));
    main.append(charts, providers(rows, rates, edit));
    if (events.length) main.append(recent(events));
    main.append(
      box(
        "us-foot",
        icon("shield", 16),
        text("This session only. Up to 128 recent requests. No prompts or responses in this view."),
      ),
    );
    return main;
  }

  async function clear() {
    const yes = await confirmAction(
      "Clear usage?",
      para(
        "This clears request totals, recent activity and custom rates for this session. Chats and media stay available.",
      ),
      "Clear usage",
      "danger",
    );
    if (yes) clearSession();
  }
  async function open() {
    if (!visible()) return;
    const options = group(
      [
        ["session", "Session", "chart"],
        ["machine", "Machine", "chip"],
      ],
      tab,
      (next) => {
        tab = next;
        ctx.root.scrollTop = 0;
        open();
      },
    );
    options.setAttribute("aria-label", "Usage views");
    const action =
      tab === "session"
        ? btn("Clear usage", "trash", clear, "secondary")
        : btn("Refresh", "refresh", open, "secondary");
    action.disabled = tab === "session" && !events.length;
    const page = box("page stack us-page", box("us-toolbar", options, action));
    ctx.root.replaceChildren(page);
    if (tab === "session") {
      page.append(session());
      return;
    }
    action.disabled = true;
    const loading = panel("us-loading", text("Reading this device…"));
    page.append(loading);
    try {
      const hw = await ctx.hardware();
      if (page.isConnected && visible()) loading.replaceWith(machine(hw));
    } catch {
      if (page.isConnected && visible())
        loading.replaceChildren(text("Device information is unavailable. Choose Refresh to try again."));
    } finally {
      action.disabled = false;
    }
  }

  let updateQueued = false;
  function record(info) {
    if (!info || !Object.hasOwn(modes, info.mode) || !Object.hasOwn(statuses, info.status)) return;
    const isLocal = info.local === true;
    const provider = ctx.provider(info.provider)?.name || (isLocal ? "Local engine" : "Cloud provider");
    const ended = valid(info.ended) && info.ended <= 8640000000000000 ? info.ended : Date.now();
    const textMode = info.mode === "chat";
    const event = {
      provider,
      local: isLocal,
      model: modelLabel(info.model),
      mode: info.mode,
      status: info.status,
      ended,
      duration: valid(info.started) && info.started <= ended ? ended - info.started : 0,
      input: textMode && valid(info.input) ? info.input : 0,
      output: textMode && valid(info.output) ? info.output : 0,
      estimated: info.estimated === true,
    };
    if (!byProvider.has(provider))
      byProvider.set(provider, { provider, local: isLocal, ...emptyTotals() });
    tally(totals, event);
    tally(byProvider.get(provider), event);
    if (isLocal) local++;
    events.push(event);
    if (events.length > historyLimit) events.shift();
    if (visible() && tab === "session" && !updateQueued) {
      updateQueued = true;
      queueMicrotask(() => {
        updateQueued = false;
        if (events.length && tab === "session") open();
      });
    }
  }

  function clearSession() {
    totals = emptyTotals();
    local = 0;
    byProvider.clear();
    rates.clear();
    ctx.clearCommitteeRates?.();
    events.length = 0;
    tab = "session";
    metric = "duration";
    ctx.root.replaceChildren();
    if (visible()) open();
  }

  return { open, record, clearSession, getRate, setRate };
}
