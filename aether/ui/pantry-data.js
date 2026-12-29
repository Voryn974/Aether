// Conservative portion parsing and stock matching, independent of the UI.
import { fmt, portion } from "./meal-data.js";
import { today, shift } from "./dates.js";

// Never coerce a free-form line to a guessed weight or convert unlike units.
// Use exact matching descriptions and only scale a single leading amount.
const fractions = {
  "¼": 0.25,
  "½": 0.5,
  "¾": 0.75,
  "⅓": 1 / 3,
  "⅔": 2 / 3,
  "⅛": 0.125,
  "⅜": 0.375,
  "⅝": 0.625,
  "⅞": 0.875,
};
export function ingredient(line) {
  const literal = { label: line, value: null };
  const text = line
    .replace(/^(\d+)?([¼½¾⅓⅔⅛⅜⅝⅞])(?= )/, (_, whole, f) => String(Number(whole || 0) + fractions[f]))
    .replace(/^(\d+(?:\.\d+)?)(g|kg|ml|mg|l|oz|lb|tsp|tbsp)(?= )/i, "$1 $2");
  const match = text.match(/^(?:(?:(\d+) )?(\d+)\/(\d+)|(\d+(?:\.\d+)?|\.\d+)) (.+)$/);
  if (!match) return literal;
  const value = match[4]
    ? Number(match[4])
    : Number(match[1] || 0) + Number(match[2]) / Number(match[3]);
  const label = match[5];
  if (
    !Number.isFinite(value) ||
    value <= 0 ||
    value > 1e6 ||
    /^(?:[-–—+/%\d]|to\b|x\b|or\b)/i.test(label)
  )
    return literal;
  return { label, value };
}

// Never convert volume to mass. Match full ingredient descriptions within a
// dimension. A label such as "cooked rice" stays separate from "dry rice".
const units = [
  ["each", "count", 1, ["each"]],
  ["mg", "mass", 0.001, ["milligram", "milligrams"]],
  ["g", "mass", 1, ["gram", "grams"]],
  ["kg", "mass", 1000, ["kilogram", "kilograms"]],
  ["oz", "mass", 28.349523125, ["ounce", "ounces"]],
  ["lb", "mass", 453.59237, ["lbs", "pound", "pounds"]],
  ["ml", "volume", 1, ["milliliter", "milliliters", "millilitre", "millilitres"]],
  ["l", "volume", 1000, ["liter", "liters", "litre", "litres"]],
  ["tsp", "volume", 4.92892159375, ["teaspoon", "teaspoons"]],
  ["tbsp", "volume", 14.78676478125, ["tablespoon", "tablespoons"]],
  ["fl oz", "volume", 29.5735295625, ["fluid ounce", "fluid ounces"]],
  ["cup", "volume", 236.5882365, ["cups"]],
];
const conversions = new Map();
export const pantryUnits = units.map(([unit, kind, factor, aliases]) => {
  for (const label of [unit, ...aliases]) conversions.set(label, { unit, kind, factor });
  return [unit, ["cup", "fl oz", "tbsp", "tsp"].includes(unit) ? "US " + unit : unit];
});

const normalize = (text) => text.trim().replace(/\s+/g, " ").toLowerCase();

function describe(label) {
  const value = normalize(label);
  const match = /^(fl oz|fluid ounces?|\S+) (.+)$/.exec(value);
  const info = match && conversions.get(match[1]);
  if (!info) return { name: label, ...conversions.get("each") };
  return { name: label.slice(match[1].length + 1), ...info };
}

export function expiry(expires, day = today()) {
  if (!expires) return "";
  if (expires < day) return "Expired";
  if (expires === day) return "Expires today";
  if (expires <= shift(day, 7)) return "Within 7 days";
  return "";
}

export const quantity = (value, unit) => fmt(value) + (unit === "each" ? "" : " " + unit);
const stockKey = (kind, name) => kind + "/" + normalize(name);

// A stock batch is available up to and including the recorded date. Allocate
// once, earliest expiry first, and stop crediting it after the date of use.
// This forecast never changes the user's pantry quantities.
function allocate(row, lots, asOf) {
  let totalCovered = 0;
  const times = [...row.byDay].sort(([a], [b]) => a.localeCompare(b));
  let next = 0;
  for (const [day, need] of times) {
    let remaining = need;
    while (next < lots.length && remaining > 0) {
      const lot = lots[next];
      if (lot.expires && (lot.expires < day || lot.expires < asOf)) {
        next++;
        continue;
      }
      const used = Math.min(lot.amount, remaining);
      remaining -= used;
      totalCovered += used;
      lot.amount -= used;
      if (!lot.amount) next++;
    }
  }
  return totalCovered;
}

export function groceries(meals, pantry = [], now = today()) {
  const batches = new Map();
  for (const item of pantry) {
    const { factor, kind } = conversions.get(item.unit);
    const key = stockKey(kind, item.name);
    if (!batches.has(key)) batches.set(key, []);
    batches.get(key).push({ amount: item.amount * factor, expires: item.expires });
  }
  for (const lots of batches.values())
    lots.sort((a, b) => (a.expires || "9999-99-99").localeCompare(b.expires || "9999-99-99"));

  const items = new Map();
  for (const meal of meals) {
    for (const line of meal.ingredients.split(/\r?\n/)) {
      const text = line.trim().replace(/\s+/g, " ");
      if (!text) continue;
      const { label, value } = ingredient(text);
      const info = value === null ? null : describe(label);
      const key = info ? stockKey(info.kind, info.name) : "free/" + label;
      const row = items.get(key) || { label, info, total: 0, byDay: new Map() };
      const needed = (value === null ? 1 : value * info.factor) * meal.servings;
      row.total += needed;
      row.byDay.set(meal.day, (row.byDay.get(meal.day) || 0) + needed);
      items.set(key, row);
    }
  }

  return [...items].map(([key, row]) => {
    const { label, info, total, byDay } = row,
      days = [...byDay.keys()].sort();
    const covered = info ? allocate(row, batches.get(key) || [], now) : 0;
    const short = total - covered < total * 1e-12 ? 0 : total - covered;
    const gross = info
      ? fmt(total / info.factor) + " " + label
      : total === 1
        ? label
        : label + " × " + portion(total);
    const name = covered && short ? fmt(short / info.factor) + " " + label : gross;
    const matching = info && info.name.length <= 180;
    return {
      name,
      gross,
      days,
      supplied: short === 0,
      covered: covered ? quantity(covered / info.factor, info.unit) : "",
      checkKey: covered ? name + " · of " + fmt(total / info.factor) : name,
      stock: matching
        ? { name: info.name, unit: info.unit, amount: Number((short / info.factor).toPrecision(8)) }
        : null,
    };
  });
}
