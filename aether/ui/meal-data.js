// Pure planning helpers. All starter values are examples per serving.
import { monday, shift, round, validDay } from "./dates.js";

const original = [
  {
    name: "Blueberry overnight oats",
    slot: "breakfast",
    ingredients: "40 g rolled oats\n120 ml milk\n60 g blueberries\n10 g chia seeds",
    instructions:
      "Mix the oats, milk and chia seeds. Cover and refrigerate overnight. Stir and top with washed blueberries.",
    kcal: 295,
    protein: 11,
    carbs: 46,
    fat: 9,
  },
  {
    name: "Lemon chickpea wrap",
    slot: "lunch",
    ingredients:
      "1 whole wheat tortilla\n75 g cooked chickpeas\n25 g hummus\n50 g cucumber\n30 g spinach\n1 tsp lemon juice",
    instructions:
      "Mash the drained chickpeas with lemon juice. Spread hummus on the tortilla, add the chickpeas, washed spinach and sliced cucumber, then roll tightly.",
    kcal: 345,
    protein: 15,
    carbs: 57,
    fat: 8,
  },
  {
    name: "Sesame tofu bowl",
    slot: "dinner",
    ingredients:
      "150 g cooked rice\n100 g firm tofu\n80 g broccoli\n1 tsp sesame oil\n1 tsp soy sauce\n1 tsp sesame seeds",
    instructions:
      "Cut drained tofu into cubes and brown in the oil. Steam the broccoli until tender. Serve over freshly cooked rice with the soy sauce and sesame seeds.",
    kcal: 402,
    protein: 21,
    carbs: 51,
    fat: 15,
  },
  {
    name: "Apple yogurt cup",
    slot: "snack",
    ingredients: "150 g plain Greek yogurt\n1 medium apple\n12 g walnuts\nGround cinnamon to taste",
    instructions:
      "Wash, core and dice the apple. Spoon the yogurt into a bowl and add the apple, crushed walnuts and a pinch of cinnamon.",
    kcal: 285,
    protein: 17,
    carbs: 33,
    fat: 11,
  },
].map((item) => ({ ...item, kind: "recipe", source: "Aether starter recipe", servings: 1 }));

// These ingredient amounts can also be checked with Estimate locally.
const measured = [
  {
    name: "Eggs, toast and orange",
    slot: "breakfast",
    ingredients: "2 boiled eggs\n1 slice whole wheat toast\n1 orange",
    instructions: "Serve peeled hard-boiled eggs with whole wheat toast and a peeled orange.",
    kcal: 294,
    protein: 17.9,
    carbs: 29.3,
    fat: 11.8,
    source: "Aether starter · USDA FDC 173424, 172689, 169097",
  },
  {
    name: "Raspberry chia yogurt",
    slot: "breakfast",
    ingredients: "1 banana\n170 g Greek yogurt\n15 g chia seeds\n100 g raspberries",
    instructions:
      "Mash the banana and stir it into the yogurt with chia. Cover and refrigerate until the seeds soften, then top with washed berries.",
    kcal: 330,
    protein: 22.3,
    carbs: 51.3,
    fat: 6.4,
    source: "Aether starter · USDA FDC 173944, 170894, 170554, 167755",
  },
  {
    name: "Banana peanut oats",
    slot: "breakfast",
    ingredients: "1/2 cup oatmeal\n1 banana\n2 tbsp peanut butter",
    instructions: "Stir peanut butter into warm cooked oatmeal and top with sliced banana.",
    kcal: 379,
    protein: 11.4,
    carbs: 48.1,
    fat: 18.6,
    source: "Aether starter · USDA FDC 173905, 173944, 172470",
  },
  {
    name: "Avocado quinoa salad",
    slot: "lunch",
    ingredients: "130 g cooked quinoa\n100 g cooked black beans\n100 g tomato\n1/2 avocado",
    instructions:
      "Mix cooked quinoa and drained cooked beans. Top with chopped washed tomato and sliced avocado.",
    kcal: 467,
    protein: 17.5,
    carbs: 63.9,
    fat: 17.9,
    source: "Aether starter · USDA FDC 168917, 173735, 170457, 171705",
  },
  {
    name: "Grilled chicken and broccoli",
    slot: "lunch",
    ingredients:
      "100 g grilled chicken breast\n150 g cooked brown rice\n100 g cooked broccoli\n1 tsp olive oil",
    instructions:
      "Slice thoroughly cooked chicken breast and serve on warm brown rice with steamed broccoli. Drizzle with oil.",
    kcal: 411,
    protein: 37.0,
    carbs: 45.6,
    fat: 9.6,
    source: "Aether starter · USDA FDC 171534, 169704, 169967, 171413",
  },
  {
    name: "Salmon and baked potato",
    slot: "dinner",
    ingredients: "120 g cooked salmon\n1 baked potato\n100 g green beans\n1 tsp olive oil",
    instructions:
      "Steam trimmed green beans until tender. Serve with cooked salmon and a hot baked potato, then drizzle with oil.",
    kcal: 483,
    protein: 32.7,
    carbs: 44.5,
    fat: 19.8,
    source: "Aether starter · USDA FDC 175168, 170093, 169141, 171413",
  },
  {
    name: "Spinach lentil rice",
    slot: "dinner",
    ingredients: "150 g cooked lentils\n150 g cooked rice\n100 g cooked spinach\n1 tsp olive oil",
    instructions:
      "Fold the cooked spinach into hot lentils and rice. Stir in the olive oil and serve warm.",
    kcal: 432,
    protein: 20.5,
    carbs: 76.3,
    fat: 5.8,
    source: "Aether starter · USDA FDC 172421, 168878, 168463, 171413",
  },
  {
    name: "Pear and almonds",
    slot: "snack",
    ingredients: "1 pear\n20 g almonds",
    instructions: "Wash and core the pear. Serve in slices with the almonds.",
    kcal: 217,
    protein: 4.8,
    carbs: 31.4,
    fat: 10.2,
    source: "Aether starter · USDA FDC 169118, 170567",
  },
  {
    name: "Crunchy chickpea salad",
    slot: "snack",
    ingredients: "100 g cooked chickpeas\n100 g cucumber\n100 g tomato",
    instructions: "Dice washed cucumber and tomato and toss with drained cooked chickpeas.",
    kcal: 197,
    protein: 10.5,
    carbs: 34.9,
    fat: 2.9,
    source: "Aether starter · USDA FDC 173757, 168409, 170457",
  },
].map((item) => ({ ...item, kind: "recipe", servings: 1 }));
export const samples = [...original, ...measured];

const numeric = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 6 });
export const fmt = (n) => numeric.format(n);
export const portion = (n) => `${fmt(n)} serving${n === 1 ? "" : "s"}`;
export const countMeals = (n) => `${n} meal${n === 1 ? "" : "s"}`;
export const weekOf = (day) => Array.from({ length: 7 }, (_, i) => shift(monday(day), i));
export const sameMeal = (a, b) =>
  a.name.trim().toLowerCase() === b.name.trim().toLowerCase() && a.slot === b.slot;
const mealFields = ({
  name,
  slot,
  servings,
  kcal,
  protein,
  carbs,
  fat,
  ingredients,
  instructions,
  source,
}) => ({ name, slot, servings, kcal, protein, carbs, fat, ingredients, instructions, source });
export const asMeal = (item, day) => ({ ...mealFields(item), kind: "meal", day });
export const asRecipe = (item) => ({ ...mealFields(item), kind: "recipe" });

export function totals(items) {
  const sums = { kcal: 0, protein: 0, carbs: 0, fat: 0 };
  for (const item of items) {
    for (const key of Object.keys(sums)) sums[key] += item[key] * item.servings;
  }
  for (const key of Object.keys(sums))
    sums[key] = key === "kcal" ? Math.round(sums[key]) : round(sums[key]);
  return sums;
}

// These are reminders, never an allergen safety guarantee. The user can add
// exact ingredient terms for other languages, brands and uncommon equivalents.
const families = [
  ["milk dairy", "milk cheese yogurt yoghurt cream butter whey casein ghee cheddar mozzarella"],
  ["egg eggs", "egg mayonnaise"],
  ["shellfish", "shellfish shrimp prawn lobster crab oyster mussel scallop clam crayfish"],
  ["fish", "fish salmon tuna cod anchovy anchovies haddock sardine trout"],
  ["peanut peanuts", "peanut groundnut arachis"],
  ["soy soya", "soy soya tofu edamame tempeh miso soybean"],
  ["wheat", "wheat bread toast pasta bagel couscous seitan"],
  ["gluten", "gluten wheat bread toast pasta bagel couscous seitan rye barley malt"],
  ["sesame", "sesame tahini hummus"],
  ["nuts nut", "nut peanut almond walnut pistachio hazelnut pecan cashew macadamia"],
].map(([keys, terms]) => [keys.split(" "), terms.split(" ")]);
families.push([["tree nuts", "tree nut"], families.at(-1)[1].slice(2)]);

const normalize = (value) =>
  value
    .normalize("NFKD")
    .toLowerCase()
    .replace(/\p{Mark}/gu, "")
    .replace(/[^\p{Letter}\p{Number}]+/gu, " ")
    .trim();

export const terms = (text) => [...new Set((text || "").split(",").map(normalize).filter(Boolean))];

function mentions(description, term) {
  return [
    term,
    term + "s",
    term.endsWith("s") ? term.slice(0, -1) : term,
    term.endsWith("ies") ? term.slice(0, -3) + "y" : term,
    term.endsWith("y") ? term.slice(0, -1) + "ies" : term,
  ].some((word) => word && description.includes(" " + word + " "));
}

function checkTerms(item, list, aliases) {
  const text = " " + normalize([item.name, item.ingredients, item.instructions].join(" ")) + " ";
  return list.filter(
    (word) =>
      mentions(text, word) ||
      (aliases &&
        families.some(
          ([keys, synonyms]) => keys.includes(word) && synonyms.some((alias) => mentions(text, alias)),
        )),
  );
}

export function concerns(item, preferences) {
  const exclusions = terms(preferences?.avoid);
  if (!exclusions.length) return [];
  if (!item.ingredients.trim()) return ["missing ingredient list"];
  return checkTerms(item, exclusions, true);
}

export function emptySlots(existing, days, mealSlots) {
  return days
    .filter(validDay)
    .flatMap((day) =>
      mealSlots
        .filter((slot) => !existing.some((entry) => entry.day === day && entry.slot === slot))
        .map((slot) => ({ day, slot })),
    );
}

// Rotate distinct recipes per meal slot. Saved recipes and preferred terms
// break ties, without inventing calorie targets or changing anyone's portions.
export function rotateRecipes({ recipes, preferences }, positions, servings) {
  const prefers = terms(preferences?.prefer);
  const unique = [];
  const seen = new Set();
  for (const recipe of recipes) {
    const key = recipe.slot + "/" + recipe.name.trim().toLowerCase();
    if (seen.has(key) || concerns(recipe, preferences).length) continue;
    seen.add(key);
    unique.push({
      recipe,
      used: 0,
      score: checkTerms(recipe, prefers, false).length + Number(!!recipe.id) * 0.5,
    });
  }
  const entries = [],
    missing = [];
  for (const { day, slot } of positions) {
    const matches = unique
      .filter((choice) => choice.recipe.slot === slot)
      .sort((a, b) => a.used - b.used || b.score - a.score);
    if (!matches.length) {
      missing.push({ day, slot });
      continue;
    }
    const choice = matches[0];
    choice.used++;
    entries.push({ ...asMeal(choice.recipe, day), servings });
  }
  return { entries, missing };
}
