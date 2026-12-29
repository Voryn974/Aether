// Match the maximum output requested by all three cloud chat adapters.
// Prices and reservations use integer millionths of a dollar. An unknown
// price is never counted as a free call, even when the cap is off.
const million = 1_000_000n;
const encoder = new TextEncoder();
export const outputLimit = 4096;
export const formatting = 1024;

export function positiveRate(n) {
  return Number.isFinite(n) && n > 0 && n <= 1e6;
}

// Use the decimal the user saw. Multiplying a float such as 1.000001 by
// 1e6 and rounding can otherwise add or lose an unintended millionth.
export function microRate(n) {
  if (!positiveRate(n)) throw Error("Enter a positive chat price.");
  const [decimal, exp] = n.toExponential().split("e");
  const digits = decimal.replace(".", "");
  const places = Number(exp) + 7 - digits.length;
  if (places >= 0) return BigInt(digits) * 10n ** BigInt(places);
  const divisor = 10n ** BigInt(-places);
  return (BigInt(digits) + divisor - 1n) / divisor;
}

export function cloudEstimate(calls, rateFor) {
  const lines = [];
  const bytes = new Map();
  let amount = 0n,
    unknown = 0;
  for (const { member, prompt } of calls) {
    if (member.local) continue;
    if (!bytes.has(prompt)) bytes.set(prompt, encoder.encode(prompt).length);
    const input = bytes.get(prompt) + formatting;
    const rate = rateFor(member);
    let cost = null;
    if (positiveRate(rate?.input) && positiveRate(rate?.output)) {
      const total = BigInt(input) * microRate(rate.input) + BigInt(outputLimit) * microRate(rate.output);
      cost = (total + million - 1n) / million;
      amount += cost;
    } else unknown++;
    // Do not retain any prompt in a cost summary.
    lines.push({ member: { provider: member.provider, model: member.model }, input, cost, rate });
  }
  return { lines, amount, unknown };
}
