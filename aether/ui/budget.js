// Committee-only estimates. Commit a reservation after all model approvals.
// Use integer millionths of a dollar, rounding up for each cloud invocation.
import {
  box,
  btn,
  closeModal,
  confirmAction,
  field,
  hint,
  input,
  make,
  modal,
  notice,
  para,
  requireValid,
  row,
  select,
  stack,
  title,
  toast,
  tool,
} from "./kit.js";
import { cloudEstimate, formatting, outputLimit, positiveRate } from "./committee-cost.js";

const currency = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 6,
});
const dollars = (value) => currency.format(Number(value) / 1e6);
const rateKey = (m) => m.provider + "/" + m.model;
const rule =
  "Counts one input token per UTF-8 byte plus " +
  formatting.toLocaleString("en-US") +
  " for formatting and up to " +
  outputLimit.toLocaleString("en-US") +
  " output tokens per cloud call. Actual billing can differ.";

function price(value, id) {
  return Object.assign(input("USD", value ?? "", "number"), {
    id,
    min: 0,
    max: 1e6,
    step: "any",
  });
}

function modelPrices(providers, current) {
  const choices = new Map(
    providers.flatMap((p) => p.modes.chat.map((model) => [p.id + "/" + model, p.name + " · " + model])),
  );
  const picker = select([...choices]);
  picker.id = "cm-price-model";
  const lines = stack();
  const fields = new Map();
  const panel = make(
    "details",
    "cm-prices",
    make("summary", "", "Model-specific prices"),
    hint(
      "Optional USD per million tokens. These prices take precedence in Committee only. Usage shows provider-wide prices. Clear Usage also clears these overrides.",
    ),
  );
  function add(key, rate) {
    if (fields.has(key)) return fields.get(key).incoming.focus();
    if (fields.size >= 64) return toast("Use up to 64 model prices.");
    const name = choices.get(key) || key;
    const incoming = price(rate?.input, "");
    const outgoing = price(rate?.output, "");
    const line = stack(
      row(
        box("grow filename", name),
        tool("Remove prices for " + name, "trash", () => {
          fields.delete(key);
          line.remove();
          picker.focus();
        }),
      ),
      box("pair", field("Model input", incoming), field("Model output", outgoing)),
    );
    line.classList.add("cm-price-entry");
    fields.set(key, { incoming, outgoing });
    lines.append(line);
    if (!rate) incoming.focus();
  }
  for (const [key, rate] of current) add(key, rate);
  const include = btn("Add prices", "plus", () => add(picker.value), "secondary");
  include.disabled = !choices.size;
  panel.append(row(box("grow", field("Model", picker)), include), lines);
  function read() {
    const result = new Map();
    for (const [key, { incoming, outgoing }] of fields) {
      for (const field of [incoming, outgoing]) {
        if (!positiveRate(field.valueAsNumber)) {
          panel.open = true;
          field.focus();
          toast("Enter two positive prices for each model or remove that override.");
          return null;
        }
      }
      result.set(key, { input: incoming.valueAsNumber, output: outgoing.valueAsNumber });
    }
    return result;
  }
  return { panel, read };
}

export function initBudget(ctx) {
  let cap = null,
    reserved = 0n,
    unpriced = false,
    pending = null,
    revision = 0,
    priceEpoch = 0,
    overrides = new Map();

  function clearPrices() {
    priceEpoch++;
    overrides.clear();
    pending = null;
    revision++;
  }
  function clearSession() {
    cap = null;
    unpriced = false;
    reserved = 0n;
    clearPrices();
  }

  function summary() {
    if (cap === null) return "Round limit off";
    if (unpriced) return dollars(cap) + " limit · Start a new round for cloud calls";
    return dollars(reserved) + " of " + dollars(cap) + " reserved";
  }

  function settings(rerender) {
    const mine = revision;
    const enabled = Object.assign(input("", "", "checkbox"), {
      id: "cm-budget-enabled",
      checked: cap !== null,
    });
    const amount = price(cap === null ? "" : Number(cap) / 1e6, "cm-budget-limit");
    amount.placeholder = "e.g. 0.50";
    amount.disabled = !enabled.checked;
    amount.required = true;
    enabled.onchange = () => {
      amount.disabled = !enabled.checked;
      if (enabled.checked) amount.focus();
    };
    const providers = ctx.state.providers.filter((p) => !p.local && p.modes.chat);
    const models = modelPrices(providers, overrides);
    const fields = providers.map((p) => {
      const rate = ctx.usage.getRate(p.name);
      const incoming = price(rate?.input, "cm-budget-in-" + p.id);
      const outgoing = price(rate?.output, "cm-budget-out-" + p.id);
      return {
        name: p.name,
        incoming,
        outgoing,
        line: box("pair", field(p.name + " · Input", incoming), field(p.name + " · Output", outgoing)),
      };
    });
    const save = btn(
      "Save budget",
      "check",
      () => {
        if (mine !== revision || !save.isConnected) return;
        if (!requireValid(amount, ...fields.flatMap((p) => [p.incoming, p.outgoing]))) return;
        if (enabled.checked && !/^(?:\d{1,7}(?:\.\d{0,6})?|\.\d{1,6})$/.test(amount.value)) {
          amount.focus();
          return toast("Use a dollar amount with up to six decimal places.");
        }
        const updates = [];
        for (const { name, incoming, outgoing } of fields) {
          if (!incoming.value && !outgoing.value) {
            updates.push([name, null]);
            continue;
          }
          if (!incoming.value || !outgoing.value) {
            (!incoming.value ? incoming : outgoing).focus();
            return toast("Enter both prices for " + name + " or clear both fields.");
          }
          updates.push([name, { input: incoming.valueAsNumber, output: outgoing.valueAsNumber }]);
        }
        const changes = models.read();
        if (!changes) return;
        for (const [name, rate] of updates) ctx.usage.setRate(name, rate);
        overrides = changes;
        cap = enabled.checked ? BigInt(Math.round(amount.valueAsNumber * 1e6)) : null;
        pending = null;
        revision++;
        closeModal();
        rerender();
      },
      "primary",
    );
    modal(
      "Committee budget",
      stack(
        box(
          "pair",
          make("label", "row", enabled, box("grow", "Limit cloud spending per round")),
          field("Round limit · USD", amount),
        ),
        hint(
          "Zero allows only local runs. Each new question gets a fresh limit. Reviews, debate and synthesis share that limit.",
        ),
        title("USD per million chat tokens"),
        hint(
          "These session rates are shared with Usage. Use your highest applicable rate for each provider. Capped cloud calls require both prices to be positive.",
        ),
        ...fields.map((p) => p.line),
        models.panel,
        notice(
          "This guard estimates costs. Set account limits with your providers for billing protection.",
          "shield",
          "warn",
        ),
      ),
      [btn("Cancel", null, closeModal), save],
    );
  }

  function button(rerender) {
    const action = btn("Budget", "shield", () => settings(rerender));
    action.id = "cm-budget";
    action.title = summary();
    action.setAttribute("aria-haspopup", "dialog");
    return action;
  }

  function rateFor(member) {
    const model = overrides.get(rateKey(member));
    if (model) return { ...model, override: true };
    const provider = ctx.provider(member.provider);
    return provider ? ctx.usage.getRate(provider.name) : null;
  }

  function calculate(calls, isNewRound) {
    const quote = cloudEstimate(calls, rateFor);
    const prior = isNewRound ? 0n : reserved;
    const total = prior + quote.amount;
    const missing = quote.lines.find((item) => item.cost === null);
    let issue = "";
    if (cap !== null && quote.lines.length) {
      if (!isNewRound && unpriced)
        issue = "This round includes uncapped requests. Start a new round for capped cloud calls.";
      else if (missing)
        issue =
          "Set positive input and output prices for " +
          (ctx.provider(missing.member.provider)?.name || "this provider") +
          " in Budget before running.";
      else if (total > cap)
        issue =
          "Round estimate " +
          dollars(total) +
          " exceeds " +
          dollars(cap) +
          ". Choose fewer cloud models or change Budget.";
    }
    return { ...quote, prior, total, issue };
  }

  function costs(quote) {
    return stack(
      ...quote.lines.map(({ member, input, cost, rate }) =>
        row(
          box(
            "grow filename",
            (ctx.provider(member.provider)?.name || member.provider) + " · " + member.model,
            hint(
              input.toLocaleString() +
                " input allowance · " +
                outputLimit.toLocaleString() +
                " output" +
                (cost === null
                  ? ""
                  : " · " +
                    (rate.override ? "Model" : "Provider") +
                    " prices $" +
                    rate.input +
                    " / $" +
                    rate.output +
                    " per million"),
            ),
          ),
          make("strong", "", cost === null ? "Unpriced" : dollars(cost)),
        ),
      ),
    );
  }

  function preview(calls, isNewRound) {
    const quote = calculate(calls, isNewRound);
    const count = quote.lines.length;
    if (!count) return { node: hint("Local only · No cloud requests"), blocked: false };
    const amount = quote.unknown
      ? quote.unknown +
        " unpriced" +
        (quote.unknown === count ? "" : " · " + dollars(quote.amount) + " priced subtotal")
      : dollars(quote.amount) + " estimate";
    const balance = !quote.issue && cap !== null ? " · " + dollars(cap - quote.total) + " left" : "";
    const details = make(
      "details",
      "cm-estimate",
      make(
        "summary",
        "",
        (isNewRound ? "New question · " : "") +
          count +
          (count === 1 ? " cloud call · " : " cloud calls · ") +
          amount +
          balance,
      ),
      costs(quote),
      hint(rule),
      quote.unknown ? hint("Set prices in Budget for a complete estimate.") : null,
      cap !== null
        ? hint(dollars(quote.prior) + " previously reserved · " + dollars(cap) + " limit")
        : null,
    );
    return {
      node: stack(details, quote.issue ? box("warn cm-price-warning", quote.issue) : null),
      blocked: !!quote.issue,
    };
  }

  async function approve(calls, isNewRound) {
    pending = null;
    const mine = ++revision;
    function decline(message) {
      // A cancelled follow-up restores its editor. Put the explanation in that
      // dialog once the caller has re-opened it, so the backdrop cannot hide it.
      setTimeout(() => {
        if (mine === revision) toast(message);
      }, 0);
      return false;
    }
    const quote = calculate(calls, isNewRound);
    const { lines, prior, total, amount, issue } = quote;
    if (issue) return decline(issue);
    if (cap !== null && lines.length) {
      const ok = await confirmAction(
        "Review round budget",
        stack(
          costs(quote),
          make("hr"),
          row(hint("Already reserved"), dollars(prior)),
          row(hint("This request"), dollars(amount)),
          row(make("strong", "", "Remaining after approval"), make("strong", "", dollars(cap - total))),
          para(rule),
          hint(
            "No refunds for stopped or failed calls. Provider charges can differ. Check the exact prompt before sending.",
          ),
        ),
        "Continue",
      );
      if (!ok || mine !== revision) return false;
    }
    pending = {
      isNewRound,
      amount: cap === null ? 0n : amount,
      lines,
      uncapped: cap === null && lines.length > 0,
    };
    return true;
  }

  function commit(isNewRound) {
    const next = pending;
    pending = null;
    if (!next || next.isNewRound !== isNewRound) throw Error("Review the round budget again.");
    for (const { member, rate } of next.lines) {
      const current = rateFor(member);
      if (current?.input !== rate?.input || current?.output !== rate?.output)
        throw Error("Rates changed. Review the round budget again.");
    }
    reserved = (isNewRound ? 0n : reserved) + next.amount;
    unpriced = (!isNewRound && unpriced) || next.uncapped;
  }

  return {
    button,
    summary,
    preview,
    approve,
    commit,
    clearSession,
    clearPrices,
    get priceEpoch() {
      return priceEpoch;
    },
  };
}
