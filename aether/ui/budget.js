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
  stack,
  title,
  toast,
} from "./kit.js";

const million = 1_000_000n;
const currency = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 6,
});
const dollars = (value) => currency.format(Number(value) / 1e6);
const valid = (quotedRate) => Number.isFinite(quotedRate) && quotedRate > 0 && quotedRate <= 1e6;
const microRate = (quotedRate) => BigInt(Math.ceil(quotedRate * 1e6));

function estimate(prompt, rate) {
  // A conservative input proxy plus room for provider chat formatting.
  // The chat adapters request a maximum of 4,096 output tokens per call.
  const tokens = BigInt(new TextEncoder().encode(prompt).length + 1024);
  const cost = tokens * microRate(rate.input) + 4096n * microRate(rate.output);
  return (cost + million - 1n) / million;
}

function price(value, id) {
  return Object.assign(input("USD", value ?? "", "number"), {
    id,
    min: 0,
    max: 1e6,
    step: "any",
  });
}

export function initBudget(ctx) {
  let cap = null,
    reserved = 0n,
    unpriced = false,
    pending = null,
    revision = 0;

  function clearSession() {
    cap = pending = null;
    unpriced = false;
    reserved = 0n;
    revision++;
  }

  function summary() {
    if (cap === null) return "Round limit off";
    if (unpriced) return dollars(cap) + " limit · Start a new round for cloud calls";
    return dollars(reserved) + " of " + dollars(cap) + " reserved";
  }

  function settings(rerender) {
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
        for (const [name, rate] of updates) ctx.usage.setRate(name, rate);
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
          "Zero allows only local runs. Each new question gets a fresh limit. Follow-up critiques and synthesis share the same round.",
        ),
        title("USD per million chat tokens"),
        hint(
          "These session rates are shared with Usage. Use your highest applicable rate for each provider. Capped cloud calls require both prices to be positive.",
        ),
        ...fields.map((p) => p.line),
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
    const cloud = calls.filter(({ member }) => !member.local);
    const rates = new Map();
    let amount = 0n;
    if (cap !== null && cloud.length) {
      if (!isNewRound && unpriced) {
        return decline(
          "This round includes uncapped requests. Start a new round for capped cloud calls.",
        );
      }
      const prior = isNewRound ? 0n : reserved;
      const breakdown = stack();
      for (const { member, prompt } of cloud) {
        const provider = ctx.provider(member.provider);
        const rate = provider && ctx.usage.getRate(provider.name);
        if (!valid(rate?.input) || !valid(rate?.output)) {
          return decline(
            "Set positive input and output prices for " +
              (provider?.name || "this provider") +
              " in Budget before running.",
          );
        }
        rates.set(provider.name, rate);
        const cost = estimate(prompt, rate);
        amount += cost;
        breakdown.append(
          row(box("grow", provider.name + " · " + member.model), make("strong", "", dollars(cost))),
        );
      }
      const total = prior + amount;
      if (total > cap) {
        return decline(
          "Round estimate " +
            dollars(total) +
            " exceeds " +
            dollars(cap) +
            ". Choose fewer cloud models or change Budget.",
        );
      }
      const ok = await confirmAction(
        "Review round budget",
        stack(
          breakdown,
          make("hr"),
          row(hint("Already reserved"), dollars(prior)),
          row(hint("This request"), dollars(amount)),
          row(make("strong", "", "Remaining after approval"), make("strong", "", dollars(cap - total))),
          para(
            "Each call reserves one input token per UTF-8 byte plus 1,024 tokens for formatting and up to 4,096 output tokens.",
          ),
          hint(
            "No refunds for stopped or failed calls. Provider charges can differ. Check the exact prompt before sending.",
          ),
        ),
        "Continue",
      );
      if (!ok || mine !== revision) return false;
    }
    pending = { isNewRound, amount, rates, uncapped: cap === null && cloud.length > 0 };
    return true;
  }

  function commit(isNewRound) {
    const next = pending;
    pending = null;
    if (!next || next.isNewRound !== isNewRound) throw Error("Review the round budget again.");
    for (const [name, rate] of next.rates) {
      const current = ctx.usage.getRate(name);
      if (current?.input !== rate.input || current?.output !== rate.output)
        throw Error("Rates changed. Review the round budget again.");
    }
    reserved = (isNewRound ? 0n : reserved) + next.amount;
    unpriced = (!isNewRound && unpriced) || next.uncapped;
  }

  return { button, summary, approve, commit, clearSession };
}
