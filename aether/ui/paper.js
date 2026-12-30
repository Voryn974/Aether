// Paper entries are local records. Stops and targets are notes for the user.
// Price changes and model output never open or close a position.
import {
  make,
  box,
  stack,
  hint,
  heading,
  chip,
  btn,
  tool,
  field,
  select,
  group,
  notice,
  toast,
  modal,
  closeModal,
  confirmAction,
  commitButton,
  editArea,
  numberField,
  requireValid,
} from "./kit.js";
import { reviewableScenario } from "./scenario.js";

const PAGE_SIZE = 10;
const MIN = 1e-8,
  MAX = 1e9;
const disclaimer = "AI-generated analysis may be inaccurate and cannot be taken as financial advice.";
const utc = (value) => new Date(value).toISOString().slice(0, 19).replace("T", " ") + " UTC";
const number = (v, digits = 0) =>
  v !== 0 && Math.abs(v) < MIN
    ? v.toExponential(3)
    : v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: 8 });
const usd = (value) =>
  Number.isFinite(value) ? (value < 0 ? "−" : "") + "$" + number(Math.abs(value), 2) : "—";
const net = (value) =>
  make("strong", value > 0 ? "good" : value < 0 ? "bad" : "", (value > 0 ? "+" : "") + usd(value));
const sideName = (trade) => (trade.side === "long" ? "Long" : "Short");
const line = (label, value, extra = null) => box("pp-line", hint(label), value, extra);
const summary = (label, value, extra) => box("pp-summary", hint(label), value, hint(extra));

// Closed results are calculated in decimal arithmetic by the local journal.
// This estimate previews an explicit exit or a compatible chart mark only.
function markedNet(trade, exit) {
  const direction = trade.side === "long" ? 1 : -1;
  const fees = ((exit + trade.entry) * trade.fee) / 100;
  return ((exit - trade.entry) * direction - fees) * trade.quantity;
}
function matchingQuote(snapshot, trade) {
  return snapshot?.symbol === trade.symbol && snapshot.synthetic === trade.synthetic ? snapshot : null;
}
function quoteLabel(snapshot, current, expired) {
  const label = make("span", snapshot.stale ? "warn" : "", snapshot.stale ? expired : current);
  label.dataset.ppStale = expired;
  return label;
}
function amount(id, optional = false) {
  const control = numberField("", optional ? 0 : MIN, MAX, "any");
  control.id = id;
  control.required = !optional;
  if (optional) control.placeholder = "Optional";
  return control;
}
function priceField(snapshot, exit = false, retainOnEdit = false) {
  const value = amount(exit ? "pp-exit" : "pp-entry");
  const usable = snapshot && snapshot.close >= MIN && snapshot.close <= MAX;
  const reference = usable
    ? snapshot.source + " · " + snapshot.interval + " · " + utc(snapshot.asOf)
    : "";
  const source = select(
    usable
      ? [
          ["chart", "Chart close"],
          ["manual", "Manual price"],
        ]
      : [["manual", "Manual price"]],
  );
  source.id = "pp-source";
  const info = hint("");
  function update() {
    const chart = source.value === "chart";
    value.readOnly = chart;
    if (chart) value.value = snapshot.close;
    else if (!retainOnEdit) value.value = "";
    info.replaceChildren(
      chart
        ? quoteLabel(snapshot, reference, "Stale data · " + reference)
        : "Enter a hypothetical USD price. No price lookup is made.",
    );
  }
  source.onchange = update;
  update();
  return {
    value,
    body: stack(
      box(
        "pair",
        field("Price input", source),
        field((exit ? "Exit" : "Entry") + " price · USD", value),
      ),
      info,
    ),
    source: () => (source.value === "chart" ? reference : "Manual price"),
  };
}
function openForm(snapshot, symbol, synthetic, submit, exercise = null) {
  const trade = { symbol, synthetic };
  const entry = priceField(matchingQuote(snapshot, trade), false, Boolean(exercise));
  const side = select([
    ["long", "Long"],
    ["short", "Short"],
  ]);
  side.id = "pp-side";
  const quantity = amount("pp-quantity");
  const stop = amount("pp-stop", true),
    target = amount("pp-target", true);
  if (exercise) {
    side.value = exercise.side;
    quantity.value = exercise.quantity;
    stop.value = exercise.stop;
    target.value = exercise.target;
  }
  const fee = numberField(0, 0, 5, "any");
  fee.id = "pp-fee";
  const note = editArea("", "Why record this simulation? What would change your view?", 1000, 2);
  note.id = "pp-note";
  const value = hint("");
  const help = hint("");
  const panel = stack(
    notice(
      synthetic
        ? "This entry belongs to Synthetic examples. Prices are for practice only."
        : "This simulation stays in your local journal. No order is sent.",
      "shield",
      synthetic ? "warn" : "",
    ),
    exercise
      ? stack(
          line("Journal", synthetic ? "Synthetic examples" : "Paper trades", chip(exercise.pair)),
          hint(
            "Range exercise · One unit is prefilled for illustration. Choose Manual price to edit the entry.",
          ),
        )
      : null,
    box("pair", field("Direction", side), field("Quantity · " + symbol, quantity)),
    entry.body,
    box("pair", field("Stop · USD", stop), field("Target · USD", target)),
    help,
    box("pair", field("Fee per side · %", fee), value),
    field("Reason or notes", note),
  );
  function preview() {
    const total = entry.value.valueAsNumber * quantity.valueAsNumber;
    value.textContent = total > 0 ? "Entry value " + usd(total) : "Fees apply on both entry and exit.";
    help.textContent =
      (side.value === "long" ? "Stop below entry, target above." : "Stop above entry, target below.") +
      " Both are reminders only. You close each trade yourself.";
  }
  panel.oninput = panel.onchange = preview;
  preview();
  const save = commitButton("Record simulation", "check", async () => {
    if (!requireValid(entry.value, quantity, stop, target, fee, note)) return;
    const payload = {
      ...trade,
      side: side.value,
      entry: entry.value.valueAsNumber,
      quantity: quantity.valueAsNumber,
      stop: stop.valueAsNumber || 0,
      target: target.valueAsNumber || 0,
      fee: fee.valueAsNumber,
      source: entry.source(),
      note: note.value.trim(),
    };
    if (payload.entry * payload.quantity > 1e12)
      return toast("Reduce the entry value to at most one trillion USD.");
    await submit("paper-open", payload, save);
  });
  save.id = "pp-confirm";
  modal(
    exercise ? "Review " + symbol + " simulation" : "New " + symbol + " paper trade",
    panel,
    [btn("Cancel", null, closeModal), save],
    "wide",
  );
}
function closeForm(snapshot, trade, submit) {
  const exit = priceField(matchingQuote(snapshot, trade), true);
  const preview = box("pp-preview");
  const body = stack(
    heading(
      sideName(trade) + " · " + number(trade.quantity) + " " + trade.symbol + " at " + usd(trade.entry),
    ),
    hint("Opened " + utc(trade.opened) + " · " + number(trade.fee) + "% fee per side"),
    exit.body,
    preview,
    hint("Closing records a final simulated result including both fees. No order is sent."),
  );
  function update() {
    const price = exit.value.valueAsNumber;
    preview.replaceChildren(
      line("Estimated net P&L", net(exit.value.checkValidity() ? markedNet(trade, price) : null)),
    );
  }
  body.oninput = body.onchange = update;
  update();
  const save = commitButton("Close simulation", "check", async () => {
    if (!requireValid(exit.value)) return;
    await submit("paper-close", { id: trade.id, exit: exit.value.valueAsNumber }, save);
  });
  save.id = "pp-confirm";
  modal("Close " + trade.symbol + " paper trade", body, [btn("Cancel", null, closeModal), save]);
}

function statistics(rows, snapshot) {
  const open = rows.filter((t) => !t.closed);
  const marked = open.filter((t) => matchingQuote(snapshot, t));
  const estimate = marked.reduce((sum, t) => sum + markedNet(t, snapshot.close), 0);
  const closed = rows.filter((t) => t.closed);
  const total = closed.reduce((sum, t) => sum + t.pnl, 0);
  const wins = closed.filter((t) => t.pnl > 0).length;
  const losses = closed.filter((t) => t.pnl < 0).length;
  const rate = closed.length ? ((wins / closed.length) * 100).toFixed(1) + "% wins" : "No closed trades";
  const price = marked.length ? snapshot.symbol + " at " + usd(snapshot.close) : "";
  const mark = marked.length
    ? quoteLabel(snapshot, price, "Stale · " + price)
    : "Select a matching chart";
  return box(
    "pp-stats",
    summary(
      "Open",
      make("strong", "", String(open.length)),
      marked.length + " of " + open.length + " marked",
    ),
    summary("Marked net P&L", net(marked.length ? estimate : null), mark),
    summary("Closed net P&L", net(closed.length ? total : null), closed.length + " closed · USD"),
    summary(
      "Wins / losses / flat",
      make("strong", "", wins + " / " + losses + " / " + (closed.length - wins - losses)),
      rate,
    ),
  );
}
function entryRow(trade, snapshot, close, remove) {
  const quote = matchingQuote(snapshot, trade);
  const price = trade.closed ? trade.exit : quote?.close;
  const result = trade.closed ? trade.pnl : quote ? markedNet(trade, price) : null;
  const label = trade.closed ? "Exit" : quote ? quoteLabel(quote, "Mark", "Stale mark") : "Mark";
  const overview = make(
    "summary",
    "pp-overview",
    box(
      "pp-item",
      make("b", "", trade.symbol + " · " + sideName(trade)),
      hint(trade.closed ? "Closed" : "Open"),
    ),
    box("pp-item", make("b", "", usd(trade.entry)), hint(number(trade.quantity) + " " + trade.symbol)),
    box("pp-item", make("b", "", usd(price)), hint(label)),
    box("pp-item", net(result), hint(trade.closed ? "Net P&L" : "Est. net P&L")),
  );
  const details = box(
    "pp-details",
    line("Opened", utc(trade.opened)),
    line("Entry source", trade.source),
    line("Fee per side", number(trade.fee) + "%"),
    line("Stop", trade.stop ? usd(trade.stop) : "—"),
    line("Target", trade.target ? usd(trade.target) : "—"),
  );
  if (trade.closed) details.append(line("Closed", utc(trade.closed)));
  else if (quote) details.append(line("Mark source", quote.source + " · " + utc(quote.asOf)));
  else details.append(hint("Select a matching " + trade.symbol + " chart to see an estimated mark."));
  if (trade.note) details.append(make("p", "pp-note", trade.note));
  const erase = tool("Delete " + trade.symbol + " simulation", "trash", remove);
  return box(
    "pp-row",
    make("details", "", overview, details),
    box("pp-actions", trade.closed ? null : btn("Close", null, close, "subtle pp-close"), erase),
  );
}
// A page contains at most ten entries, keeping even long notes below the
// note editor's limit. Indent free text so it remains plain Markdown content.
function journalText(rows, snapshot, start, total) {
  const lines = [
    "# Paper journal",
    "",
    disclaimer,
    "",
    "Local simulation only. All amounts are hypothetical USD.",
    rows[0].synthetic ? "Synthetic examples only." : "Paper trades.",
    "Showing entries " +
      (start + 1) +
      "–" +
      (start + rows.length) +
      " of " +
      total +
      " matching this view.",
    "Prepared " + utc(Date.now()) + ".",
  ];
  for (const trade of rows) {
    lines.push(
      "",
      "## " + trade.symbol + " · " + sideName(trade),
      "",
      "Opened " +
        utc(trade.opened) +
        " · " +
        number(trade.quantity) +
        " " +
        trade.symbol +
        " at " +
        usd(trade.entry) +
        ".",
      "Entry source",
      "",
      "    " + trade.source.replaceAll("\n", "\n    "),
      "",
      "Fee per side " +
        number(trade.fee) +
        "%. Stop " +
        (trade.stop ? usd(trade.stop) : "unset") +
        ". Target " +
        (trade.target ? usd(trade.target) : "unset") +
        ".",
    );
    if (trade.closed)
      lines.push(
        "Closed " + utc(trade.closed) + " at " + usd(trade.exit) + ". Net P&L " + usd(trade.pnl) + ".",
      );
    else if (matchingQuote(snapshot, trade))
      lines.push(
        "Open. " +
          (snapshot.stale ? "Stale mark" : "Mark") +
          " " +
          usd(snapshot.close) +
          " from " +
          snapshot.source +
          " at " +
          utc(snapshot.asOf) +
          ". Estimated net P&L " +
          usd(markedNet(trade, snapshot.close)) +
          ".",
      );
    else lines.push("Open. No matching mark in this view.");
    if (trade.note)
      lines.push("", "Reason or notes", "", "    " + trade.note.replaceAll("\n", "\n    "));
  }
  return lines.join("\n");
}

// Name what another window changed, including entries the current filters hide.
function journalChanges(before, after) {
  const known = new Map(before.map((t) => [t.id, t]));
  const kept = new Set(after.map((t) => t.id));
  const lines = [];
  for (const t of after) {
    const old = known.get(t.id);
    if (old && old.closed === t.closed) continue;
    lines.push(
      (old ? "Closed: " : "Added: ") +
        [t.symbol, sideName(t), number(t.quantity) + " at " + usd(t.entry)].join(" · ") +
        (t.synthetic ? " · Synthetic example" : " · Paper trade"),
    );
  }
  const removed = before.filter((t) => !kept.has(t.id)).length;
  if (removed) lines.push("Removed: " + removed + (removed === 1 ? " entry" : " entries"));
  const list = lines.slice(0, 5).map((text) => make("div", "", text));
  if (lines.length > 5) list.push(hint("+" + (lines.length - 5) + " more"));
  return stack(
    notice("The journal changed in another window. Nothing was cleared.", "shield", "warn"),
    box("pp-changes", ...list),
  );
}

export function initPaper(ctx) {
  const root = box("card pp-page");
  let snapshot = null,
    initialRead = null,
    symbol = "",
    entries = null,
    revision = "",
    error = "";
  let synthetic = null,
    status = "all",
    asset = "",
    start = 0,
    session = 0,
    busy = false;
  function clearSession() {
    session++;
    entries = snapshot = synthetic = initialRead = null;
    error = asset = symbol = revision = "";
    status = "all";
    start = 0;
    busy = false;
    root.replaceChildren();
  }
  async function submit(action = "paper", payload = {}, owner = null) {
    if (busy) return toast("Wait for the current journal change to finish.");
    const ticket = session;
    busy = true;
    try {
      const data = await ctx.api(action, payload);
      if (ticket !== session) return;
      error = "";
      entries = data.entries;
      revision = data.revision;
      if (action === "paper-open" || action === "paper-clear") {
        if (action === "paper-open") synthetic = payload.synthetic;
        status = "all";
        asset = "";
        start = 0;
      }
      if (owner?.isConnected && owner.closest("dialog")?.open) closeModal();
      return data;
    } catch (e) {
      if (ticket !== session) return;
      if (action === "paper") error = e.message;
      else if (ctx.active() === "market" && (!owner || owner.isConnected)) toast(e.message);
    } finally {
      if (ticket === session) {
        busy = false;
        paint();
      }
    }
  }
  async function remove(trade) {
    const message = hint("Delete this " + trade.symbol + " simulation and its notes?");
    if (await confirmAction("Delete simulation?", message, "Delete", "danger"))
      await submit("paper-delete", { id: trade.id, confirm: true });
  }
  // The local journal clears only the entries reviewed here. If another window
  // saved a change meanwhile, it keeps everything and this asks again.
  async function clearAll() {
    const ticket = session;
    let changes = null;
    while (true) {
      const reviewed = { entries, revision };
      const count = entries.length + (entries.length === 1 ? " entry" : " entries");
      const warning = hint(
        "Everything in this journal will be removed from this device: " +
          count +
          ", open and closed, including synthetic examples. This cannot be undone.",
      );
      const answer = confirmAction(
        changes ? "Clear the updated journal?" : "Clear paper journal?",
        changes ? stack(changes, warning) : warning,
        "Clear all",
        "danger",
      );
      if (changes) {
        // A double click on the earlier button must not approve this new review.
        const accept = document.querySelector("#dialogactions .danger");
        accept.disabled = true;
        setTimeout(() => (accept.disabled = false), 1000);
      }
      if (!(await answer) || ticket !== session) return;
      const result = await submit("paper-clear", { confirm: true, revision: reviewed.revision });
      if (!result?.changed) return;
      changes = journalChanges(reviewed.entries, entries);
      const added = entries.find((t) => !reviewed.entries.some((old) => old.id === t.id));
      if (added) {
        synthetic = added.synthetic;
        paint();
      }
      if (
        !entries.length ||
        ticket !== session ||
        ctx.active() !== "market" ||
        !root.isConnected ||
        document.querySelector("dialog[open]")
      )
        return toast("The paper journal changed in another window. Nothing was cleared here.");
    }
  }
  function paint() {
    if (error) {
      root.replaceChildren(
        heading("Paper journal"),
        notice(error, "shield", "warn"),
        btn("Try again", "refresh", () => submit()),
      );
      return;
    }
    if (entries === null) {
      root.replaceChildren(heading("Paper journal"), hint("Reading local journal…"));
      return;
    }
    const open = btn(
      "New " + symbol + " simulation",
      "plus",
      () => openForm(snapshot, symbol, synthetic, submit),
      "primary",
    );
    open.id = "pp-open";
    open.disabled = entries.length >= 1000;
    const erase = tool("Clear paper journal", "trash", () => clearAll());
    erase.disabled = !entries.length;
    erase.id = "pp-clear";
    const mode = group(
      [
        ["paper", "Paper trades"],
        ["sample", "Synthetic examples"],
      ],
      synthetic ? "sample" : "paper",
      (value) => {
        synthetic = value === "sample";
        start = 0;
        asset = "";
        status = "all";
        paint();
      },
    );
    mode.classList.add("pp-mode");
    const category = entries.filter((t) => t.synthetic === synthetic);
    const symbols = [...new Set(category.map((t) => t.symbol))].sort();
    if (!symbols.includes(asset)) asset = "";
    const assets = select([["", "All assets"], ...symbols], asset);
    assets.setAttribute("aria-label", "Filter assets");
    assets.onchange = () => {
      asset = assets.value;
      start = 0;
      paint();
    };
    const filter = select(
      [
        ["all", "All states"],
        ["open", "Open"],
        ["closed", "Closed"],
      ],
      status,
    );
    filter.setAttribute("aria-label", "Filter status");
    filter.onchange = () => {
      status = filter.value;
      start = 0;
      paint();
    };
    const scoped = category.filter((t) => !asset || t.symbol === asset);
    const rows = scoped.filter((t) => status === "all" || status === (t.closed ? "closed" : "open"));
    if (start >= rows.length) start = Math.max(0, Math.floor((rows.length - 1) / PAGE_SIZE) * PAGE_SIZE);
    const items = rows.slice(start, start + PAGE_SIZE);
    const save = btn(
      "Save page to Obsidian",
      "book",
      () => ctx.saveNote(journalText(items, snapshot, start, rows.length), "Paper journal"),
      "secondary",
    );
    save.disabled = !items.length;
    save.id = "pp-save";
    const content = box("pp-rows");
    if (!rows.length) content.append(hint("No simulations match this view."));
    for (const t of items)
      content.append(
        entryRow(
          t,
          snapshot,
          () => closeForm(snapshot, t, submit),
          () => remove(t),
        ),
      );
    const prev = tool("Previous entries", "left", () => {
      start -= PAGE_SIZE;
      paint();
    });
    const next = tool("Next entries", "right", () => {
      start += PAGE_SIZE;
      paint();
    });
    prev.disabled = start === 0;
    next.disabled = start + items.length >= rows.length;
    const page = rows.length
      ? start + 1 + "–" + (start + items.length) + " of " + rows.length
      : "0 entries";
    root.replaceChildren(
      box("pp-bar", box("pp-actions", heading("Paper journal"), chip("Simulation only")), open),
      hint(
        "No real orders. Journal entries stay on this device across sessions. Estimated marks use only a matching chart and include fees on both sides.",
      ),
      box("pp-bar", mode, box("pp-actions", assets, filter)),
      statistics(scoped, snapshot),
      content,
      box("pp-bar", box("pp-actions", prev, hint(page), next), box("pp-actions", save, erase)),
    );
    if (entries.length >= 1000)
      root.append(hint("The journal holds 1,000 entries. Delete an entry to make room."));
  }
  function render(quote, activeSymbol) {
    if (synthetic === null || Boolean(snapshot?.synthetic) !== Boolean(quote?.synthetic))
      synthetic = Boolean(quote?.synthetic);
    symbol = activeSymbol;
    snapshot = quote;
    paint();
    if (entries === null && !busy) initialRead = submit();
    return root;
  }
  function refreshMarks() {
    if (!snapshot?.stale) return;
    // Refresh labels in place. Preserve filters, expanded rows and any
    // in-progress trade edits in the shared dialog.
    for (const label of document.querySelectorAll(
      "#market-paper [data-pp-stale], dialog[open] [data-pp-stale]",
    )) {
      label.textContent = label.dataset.ppStale;
      label.classList.add("warn");
    }
  }
  async function reviewScenario(quote, proposed) {
    const ticket = session;
    // Opening the journal from a research round may also be its first read.
    if (entries === null && initialRead) await initialRead;
    if (
      session !== ticket ||
      !root.isConnected ||
      root.closest("[hidden]") ||
      ctx.active() !== "market" ||
      document.querySelector("dialog[open]")
    )
      return;
    const changed = "This chart changed or expired. Review the latest range before recording.";
    function checked() {
      if (
        ticket !== session ||
        ctx.active() !== "market" ||
        !root.isConnected ||
        root.closest("[hidden]") ||
        snapshot !== quote ||
        symbol !== quote?.symbol
      )
        return null;
      return reviewableScenario(snapshot, proposed, Date.now());
    }
    const exercise = checked();
    if (!exercise) return toast(changed);
    if (error || entries === null || busy) return toast("Check the paper journal and try again.");
    if (entries.length >= 1000) return toast("The journal is full. Delete a simulation to make room.");
    // Keep the source group tied to the chart even if the journal is currently
    // filtered to the other group. Change that filter only after a saved entry.
    function record(action, payload, owner) {
      if (!checked() || payload.synthetic !== exercise.synthetic || payload.symbol !== exercise.symbol)
        return toast(changed);
      return submit(action, payload, owner);
    }
    openForm(snapshot, exercise.symbol, exercise.synthetic, record, exercise);
  }
  return { render, refreshMarks, clearSession, reviewScenario };
}
