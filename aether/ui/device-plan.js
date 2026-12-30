// Wording for the sidebar's device readings. Missing values stay missing.
export const known = (n) => Number.isFinite(n) && n >= 0;
export const whole = (unit, label = "") => (n) => Math.round(n) + unit + label;

const gib = 2 ** 30;
const size = (n) => (n < gib ? Math.round(n / 2 ** 20) + " MiB" : (n / gib).toFixed(1) + " GiB");

// "11.2 of 32 GiB" when both amounts share a unit. One fixed decimal keeps the
// text from shifting as the amount in use changes.
export function amounts(used, total) {
  const limit = size(total).replace(".0 ", " ");
  if (!known(used)) return limit + " total";
  const [value, unit] = size(used).split(" ");
  return (limit.endsWith(unit) ? value : value + " " + unit) + " of " + limit;
}

// The collapsed widget has room for one card. Follow the largest one.
export function mainCard(gpus) {
  const cards = gpus.filter((gpu) => gpu.total > 0);
  return cards.sort((a, b) => b.total - a.total)[0] || null;
}

export function vramLine(gpus) {
  const card = mainCard(gpus);
  if (card) {
    const text = card.asleep ? "Asleep" : amounts(card.used, card.total);
    return { text, share: known(card.used) ? card.used / card.total : null };
  }
  const text = gpus.some((gpu) => gpu.asleep)
    ? "Asleep"
    : gpus.some((gpu) => gpu.unified)
      ? "Shared with RAM"
      : "Not reported";
  return { text, share: null };
}

// Rows of [label, value]. A null value is shown as not reported.
export function cardRows(gpu) {
  if (gpu.asleep) return [["Status", "Asleep to save power"]];
  const show = (value, text) => (known(value) ? text(value) : null);
  const memory = gpu.unified
    ? ["Shared RAM in use", show(gpu.used, size)]
    : [
        "VRAM",
        gpu.total > 0 ? amounts(gpu.used, gpu.total) : show(gpu.used, (n) => size(n) + " in use"),
      ];
  const rows = [
    ["GPU usage", show(gpu.usage, whole("%"))],
    memory,
    ["Temperature", show(gpu.temperature, whole(" °C"))],
    ["Power", show(gpu.watts, whole(" W")) ?? show(gpu.powerPercent, whole("%", " of limit"))],
    ["Fan", show(gpu.fanRpm, whole(" RPM")) ?? show(gpu.fanPercent, whole("%"))],
  ];
  for (const [label, value] of [
    ["GPU clock", gpu.coreMhz],
    ["Memory clock", gpu.memoryMhz],
  ])
    if (known(value)) rows.push([label, whole(" MHz")(value)]);
  return rows;
}
