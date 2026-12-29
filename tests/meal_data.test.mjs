import test from "node:test";
import assert from "node:assert/strict";
import {
  asMeal,
  concerns,
  emptySlots,
  rotateRecipes,
  samples,
  totals,
  weekOf,
} from "../aether/ui/meal-data.js";
import { expiry, groceries, ingredient } from "../aether/ui/pantry-data.js";

const monday = "2028-02-28";
const days = weekOf("2028-02-29");
const lot = (amount, unit = "g", expires = "", name = "oats") => ({ amount, unit, expires, name });
const meal = (ingredients, servings = 1, day = monday) => ({ ingredients, servings, day });
const stock = [
  lot(1000, "g", "2028-02-27"),
  lot(50, "g", days[4]),
  lot(80, "g", days[0]),
  lot(0.025, "kg"),
];
const preferences = { avoid: "Dairy, egg, SESAME, peanuts", prefer: "lentils" };

test("Slot proposals retain existing dishes, rotate recipes and use per-serving nutrition", () => {
  const prior = asMeal(samples[0], monday);
  const slots = emptySlots([prior], days, ["breakfast", "dinner"]);
  assert.equal(slots.length, 13);
  assert.deepEqual(slots[0], { day: monday, slot: "dinner" });
  const proposal = rotateRecipes({ recipes: samples, preferences }, slots, 1.5);
  assert.equal(proposal.missing.length, 6);
  assert.equal(proposal.entries.length, 7);
  assert.match(proposal.entries[0].name, /lentil/i);
  assert.notEqual(proposal.entries[0].name, proposal.entries[1].name);
  assert.ok(
    proposal.entries.every(
      (i) => i.kind === "meal" && i.servings === 1.5 && i.slot === "dinner" && !i.id,
    ),
  );
  assert.deepEqual(totals([proposal.entries[0]]), { kcal: 648, protein: 30.8, carbs: 114.5, fat: 8.7 });
  assert.equal(prior.servings, 1);
});

test("Recognized exclusions check ingredients, titles, preparation and missing ingredient lists", () => {
  const check = (ingredients, name = "", instructions = "") =>
    concerns({ ingredients, name, instructions }, preferences);
  assert.deepEqual(check("100 g cheese"), ["dairy"]);
  assert.deepEqual(check("2 apples", "Boiled eggs", "Top with hummus."), ["egg", "sesame"]);
  assert.deepEqual(check("1 tsp peanut oil"), ["peanuts"]);
  assert.deepEqual(check("1 eggplant"), []);
  assert.deepEqual(check(""), ["missing ingredient list"]);
  assert.deepEqual(concerns({ ingredients: "150 g salmon" }, { avoid: "fish" }), ["fish"]);
});

test("Saved recipes are copied without IDs or side effects, with one entry per day and slot", () => {
  const recipe = Object.freeze({ ...samples[0], name: "Private dish", id: "d".repeat(32) });
  const { entries } = rotateRecipes(
    { recipes: [samples[0], recipe] },
    emptySlots([], days, ["breakfast"]),
    0.75,
  );
  assert.equal(entries[0].name, recipe.name);
  assert.equal(entries[1].name, samples[0].name);
  assert.ok(entries.every((e) => !("id" in e)));
  entries[0].name = "Changed";
  assert.equal(recipe.name, "Private dish");
});

test("Serving arithmetic, exact counts and ambiguous text preserve legacy grocery labels", () => {
  const [a, b, c, d, e] = groceries([
    meal("1/2 cup oats\n20g cocoa\n1 1/2 tbsp seeds\nSalt to taste\n2% milk", 2),
  ]);
  assert.deepEqual(
    [a, b, c, d, e].map((v) => v.name),
    ["1 cup oats", "40 g cocoa", "3 tbsp seeds", "Salt to taste × 2 servings", "2% milk × 2 servings"],
  );
  assert.ok([a, b, c, d, e].every((v) => v.name === v.checkKey && !v.supplied));
  for (const text of [
    "1 to 2 cups beans",
    "3 x 12 oz cans",
    "Salt",
    "1/0 tsp milk",
    "0 g milk",
    "1-3 bananas",
  ])
    assert.equal(ingredient(text).value, null);
});

test("A batch is allocated once, using earliest expiry first and respecting each meal date", () => {
  const before = structuredClone(stock);
  const need = [meal("60 grams oats", 1, days[5]), meal("40 g oats", 2), meal("40 g oats", 1, days[4])];
  const [row] = groceries(need, stock, monday);
  assert.equal(row.gross, "180 grams oats");
  assert.equal(row.covered, "145 g");
  assert.equal(row.name, "35 grams oats");
  assert.deepEqual(row.days, [days[0], days[4], days[5]]);
  assert.deepEqual(row.stock, { amount: 35, name: "oats", unit: "g" });
  assert.notEqual(row.checkKey, row.name);
  assert.deepEqual(stock, before);
  assert.equal(groceries(need, stock, days[5])[0].covered, "25 g");
  assert.equal(expiry(days[0], monday), "Expires today");
  assert.equal(expiry(days[0], days[1]), "Expired");
  assert.equal(expiry(days[6], monday), "Within 7 days");
});

test("Stock combines only compatible units and full preparation names", () => {
  const rows = groceries(
    [meal("1 kg oats\n500 g OATS\n1/2 cup oats\n1 tbsp oats\n2 oats\n100 g toasted oats\n50 g rice")],
    [lot(1500), lot(3, "tsp"), lot(60, "ml", "", "rice")],
    monday,
  );
  assert.equal(rows.length, 5);
  assert.equal(rows[0].name, "1.5 kg oats");
  assert.equal(rows[0].supplied, true);
  assert.equal(rows[1].name, "0.5 cup oats");
  assert.equal(rows[2].name, "2 oats");
  assert.equal(rows[3].name, "100 g toasted oats");
  assert.equal(rows[4].name, "50 g rice");
  assert.ok(rows.slice(2).every((v) => !v.covered));
  assert.equal(groceries([meal("16 oz oats")], [lot(1, "lb")], monday)[0].supplied, true);
});
