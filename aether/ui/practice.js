// A self-contained exercise on fictional candles. Runs live in this view's
// memory. Nothing here reads a price feed, calls a model or writes the journal.
import {
  make,
  box,
  stack,
  hint,
  heading,
  para,
  chip,
  btn,
  field,
  group,
  notice,
  toast,
  numberField,
} from "./kit.js";
import {
  START_BALANCE,
  confirm,
  dollars,
  exercises,
  find,
  lastBar,
  quote,
  remaining,
  resolve,
  reveal,
  sell,
  skip,
  startRun,
  visible,
} from "./practice-plan.js";

const plain = (value) =>
  value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 8 });
const usd = (amount) => "$" + plain(dollars(amount));
const price = (cents) => "$" + plain(cents / 100);
const signed = (amount) => (amount < 0 ? "−" : "+") + "$" + plain(Math.abs(dollars(amount)));
const line = (label, value) => box("px-line", hint(label), make("strong", "", value));
const readout = (bar) =>
  "Open " +
  price(bar.open) +
  ", high " +
  price(bar.high) +
  ", low " +
  price(bar.low) +
  ", close " +
  price(bar.close);

function svg(tag, attrs, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
}

// Scale to revealed candles and the learner's own levels only. A fixed scale
// for the whole series would hint at prices that are still hidden.
function chart(run) {
  const bars = visible(run);
  const total = find(run.id).candles.length;
  const { position } = run;
  const levels = position
    ? [
        ["Target", position.target, "sc-target"],
        ["Entry", position.entry, "sc-entry"],
        ["Stop", position.stop, "sc-stop"],
      ]
    : [["Last close", lastBar(run).close, "sc-entry"]];
  const values = [...bars.flatMap((b) => [b.high, b.low]), ...levels.map(([, value]) => value)];
  const high = Math.max(...values),
    low = Math.min(...values);
  const y = (value) => 14 + (212 * (high - value)) / (high - low);
  const step = 600 / total;
  const plot = svg("svg", {
    class: "px-plot",
    viewBox: "0 0 600 240",
    preserveAspectRatio: "none",
    role: "img",
    "aria-label":
      bars.length +
      " of " +
      total +
      " fictional candles shown. Latest: " +
      readout(bars.at(-1)) +
      ". " +
      levels.map(([label, value]) => label + " " + price(value)).join(", ") +
      ".",
  });
  bars.forEach((bar, i) => {
    const x = (i + 0.5) * step;
    const top = y(Math.max(bar.open, bar.close));
    const kind = bar.close === bar.open ? "sc-flat" : bar.close > bar.open ? "sc-up" : "sc-down";
    const candle = svg("g", { class: "sc-candle px-candle " + kind });
    candle.append(
      svg("line", { x1: x, x2: x, y1: y(bar.high), y2: y(bar.low) }),
      svg("rect", {
        x: x - step * 0.32,
        y: top,
        width: step * 0.64,
        height: Math.max(1.2, y(Math.min(bar.open, bar.close)) - top),
      }),
    );
    plot.append(candle);
  });
  if (position)
    plot.append(
      svg("line", {
        class: "px-opened",
        x1: position.opened * step,
        x2: position.opened * step,
        y1: 0,
        y2: 240,
      }),
    );
  const legend = box("px-levels");
  for (const [label, value, cls] of levels) {
    plot.append(svg("path", { class: "sc-guide " + cls, d: "M0 " + y(value) + "H600" }));
    legend.append(make("span", "px-level " + cls, label + " ", make("b", "", price(value))));
  }
  return stack(box("px-chart", plot), legend);
}
function table(run) {
  const head = make("tr");
  for (const name of ["Candle", "Open", "High", "Low", "Close"])
    head.append(Object.assign(make("th", "", name), { scope: "col" }));
  const body = make("tbody");
  visible(run).forEach((bar, i) => {
    const cells = [bar.open, bar.high, bar.low, bar.close].map((value) => make("td", "", price(value)));
    body.append(
      make("tr", "", Object.assign(make("th", "", String(i + 1)), { scope: "row" }), ...cells),
    );
  });
  return box("px-table", make("table", "", make("thead", "", head), body));
}

const titles = {
  stop: "Sold at the stop",
  target: "Sold at the target",
  sold: "Sold at the last close",
  ended: "Sold when the candles ran out",
  skipped: "You skipped this exercise",
  waited: "You waited to the end",
  unknown: "Result left open",
};
function balanceText(run) {
  if (run.cash !== null) return usd(run.cash);
  const { atStop, atTarget } = run.position;
  return usd(atStop) + " or " + usd(atTarget);
}
function outcomeTitle({ outcome }) {
  return titles[outcome.kind] + (outcome.assumed ? " (your assumption)" : "");
}

export function initPractice(ctx) {
  const root = box("card px-page");
  // The live region stays in the page while the parts around it are repainted.
  // Screen readers can miss a region that is replaced together with its text.
  const top = box("px-top"),
    status = make("p", "px-status"),
    view = box("px-view");
  status.setAttribute("role", "status");
  root.append(top, status, view);
  let runs, forms, selected, showTable;
  function reset() {
    runs = new Map(exercises.map(({ id }) => [id, startRun(id)]));
    forms = new Map();
    selected = exercises[0].id;
    showTable = false;
    status.textContent = "";
    top.replaceChildren();
    view.replaceChildren();
  }
  reset();

  const current = () => runs.get(selected);
  const formFor = (id) => {
    if (!forms.has(id)) {
      const { units, stop, target } = find(id);
      forms.set(id, { units, stop, target, fee: 0.1 });
    }
    return forms.get(id);
  };
  // Every change goes through one of the pure rules, then repaints. A control
  // keeps the keyboard within a phase. A new phase moves to its heading, so a
  // repeated key press cannot run past a pause or a result.
  function act(rule) {
    const before = document.activeElement?.id;
    const { phase } = current();
    let next;
    try {
      next = rule(current());
    } catch (error) {
      return toast(error.message);
    }
    runs.set(selected, next);
    paint();
    const same = phase === next.phase && before && view.querySelector("#" + before);
    (same || view.querySelector("#px-decision")).focus();
  }
  function describe(run) {
    const { title, candles } = find(run.id);
    const at = title + ", candle " + run.shown + " of " + candles.length + ". ";
    if (run.phase === "unclear")
      return at + "This candle reached both your stop and your target. Paused.";
    if (run.phase === "done" && run.outcome.at === run.shown)
      return at + outcomeTitle(run) + ". Ending balance " + balanceText(run) + ".";
    return at + readout(lastBar(run)) + ".";
  }
  function button(id, label, glyph, rule, cls = "secondary") {
    return Object.assign(
      btn(label, glyph, () => act(rule), cls),
      { id },
    );
  }

  function decide(run) {
    const form = formFor(run.id);
    const preview = box("px-preview");
    const control = (key, label, max) => {
      const node = numberField(Number.isNaN(form[key]) ? "" : form[key], 0, max, 0.01);
      node.id = "px-" + key;
      node.oninput = () => {
        form[key] = node.valueAsNumber;
        update();
      };
      return field(label, node);
    };
    function update() {
      try {
        const plan = quote(run, form);
        preview.replaceChildren(
          line("Cost with fee", usd(plan.cost)),
          line("Balance if sold at the stop", usd(plan.atStop)),
          line("Balance if sold at the target", usd(plan.atTarget)),
        );
      } catch (error) {
        preview.replaceChildren(make("p", "warn", error.message));
      }
    }
    update();
    return [
      para(
        "The last close is " +
          price(lastBar(run).close) +
          ". Wait to see one more candle, skip the exercise, or confirm a simulated purchase at this price.",
      ),
      box(
        "px-fields",
        control("units", "Units", 10000),
        control("fee", "Fee per side · %", 5),
        control("stop", "Stop · USD", 1e6),
        control("target", "Target · USD", 1e6),
      ),
      preview,
      box(
        "px-actions",
        button("px-next", "Wait one candle", "right", reveal),
        button("px-skip", "Skip", "close", skip),
        button("px-confirm", "Confirm simulated buy", "check", (r) => confirm(r, form), "primary"),
      ),
    ];
  }
  function holding(run) {
    const { position } = run;
    return [
      line("Bought", position.units / 100 + " at " + price(position.entry)),
      line("Cost with fee", usd(position.cost)),
      line("Cash left", usd(run.cash)),
      hint("The exercise sells at your stop or target when a later candle reaches one of them."),
      box(
        "px-actions",
        button("px-sell", "Sell at last close", "close", sell),
        button("px-next", "Next candle", "right", reveal, "primary"),
      ),
    ];
  }
  function unclear(run) {
    const bar = lastBar(run);
    const { stop, target, atStop, atTarget } = run.position;
    return [
      notice(
        "This candle fell to " +
          price(bar.low) +
          " and rose to " +
          price(bar.high) +
          ", so it reached both your stop at " +
          price(stop) +
          " and your target at " +
          price(target) +
          ".",
        "shield",
        "warn",
      ),
      para(
        "A candle records only its open, high, low and close. It does not say whether the high or the low came first, so nobody can tell from this chart which sale would have happened. Shorter candles could settle it. This exercise has none.",
      ),
      line("If the stop came first", usd(atStop)),
      line("If the target came first", usd(atTarget)),
      hint(
        "Assuming the stop came first is the cautious choice. Any choice is recorded as your assumption.",
      ),
      box(
        "px-actions",
        button("px-assume-stop", "Assume stop first", null, (r) => resolve(r, "stop")),
        button("px-assume-target", "Assume target first", null, (r) => resolve(r, "target")),
        button("px-unknown", "Leave it open", null, (r) => resolve(r, "unknown")),
      ),
    ];
  }
  function done(run) {
    const { outcome, position } = run;
    const items = [];
    if (outcome.price) {
      const rate = (cents) => cents * position.units * position.fee;
      const sale = outcome.price * position.units * 10000;
      const fees = rate(position.entry) + rate(outcome.price);
      items.push(
        line("Bought", position.units / 100 + " at " + price(position.entry)),
        line("Sold", position.units / 100 + " at " + price(outcome.price)),
        line("Price change", signed(sale - position.entry * position.units * 10000)),
        line("Fees, both sides", "−" + usd(fees)),
      );
    } else if (outcome.kind === "unknown")
      items.push(
        para("The candle cannot show which level came first, so both balances remain possible."),
      );
    else items.push(para("No simulated position was opened, so the balance did not change."));
    const ending = line("Ending balance", balanceText(run));
    ending.id = "px-ending";
    items.push(ending);
    const next = exercises[exercises.findIndex(({ id }) => id === run.id) + 1];
    if (remaining(run))
      items.push(hint("You can keep revealing candles. They no longer affect this result."));
    items.push(
      box(
        "px-actions",
        remaining(run) ? button("px-next", "Next candle", "right", reveal) : null,
        button("px-again", "Start over", "refresh", (r) => startRun(r.id)),
        next
          ? Object.assign(
              btn("Next exercise", "arrow", () => choose(next.id), "primary"),
              { id: "px-following" },
            )
          : null,
      ),
    );
    return items;
  }
  const phases = {
    decide: ["Your decision", decide],
    holding: ["Simulated position open", holding],
    unclear: ["The order is unknown", unclear],
    done: ["", done],
  };

  function results() {
    const finished = exercises.filter(({ id }) => runs.get(id).phase === "done");
    if (!finished.length) return null;
    return box(
      "px-results",
      heading("Results this session"),
      ...finished.map(({ id, title }) => {
        const run = runs.get(id);
        return box(
          "px-line",
          hint(title + " · " + outcomeTitle(run)),
          make("strong", "", balanceText(run)),
        );
      }),
    );
  }
  function choose(id) {
    selected = id;
    paint();
    top.querySelector(".px-exercises [aria-pressed=true]")?.focus();
  }
  function paint() {
    const run = current();
    const [title, body] = phases[run.phase];
    const decision = heading(title || outcomeTitle(run));
    decision.id = "px-decision";
    decision.tabIndex = -1;
    const picker = group(
      exercises.map((item) => [item.id, item.title]),
      selected,
      choose,
    );
    picker.classList.add("px-exercises");
    picker.setAttribute("aria-label", "Practice exercises");
    const list = make("details", "px-candles", make("summary", "", "Candle values"), table(run));
    list.open = showTable;
    list.ontoggle = () => {
      if (list.isConnected) showTable = list.open;
    };
    top.replaceChildren(
      box(
        "px-head",
        box("px-actions", heading("Practice trades"), chip("Fictional prices", "warn")),
        picker,
      ),
      hint(
        "Each exercise starts with $" +
          START_BALANCE.toLocaleString("en-US") +
          " of pretend money and reveals one candle at a time. It works offline and uses no AI. No order is sent, and results stay out of the paper journal.",
      ),
    );
    view.replaceChildren(
      ...[
        box("px-body", box("px-visual", chart(run), list), box("px-panel", decision, ...body(run))),
        results(),
      ].filter(Boolean),
    );
    status.textContent = describe(run);
  }
  return {
    render() {
      paint();
      return root;
    },
    clearSession: reset,
  };
}
