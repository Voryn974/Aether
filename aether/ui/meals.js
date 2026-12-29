// The calendar is a plan. Only the independent, reviewed log action writes food.
import {
  make,
  box,
  row,
  stack,
  para,
  hint,
  heading,
  title,
  chip,
  spacer,
  btn,
  tool,
  field,
  input,
  select,
  group,
  section,
  toast,
  problem,
  modal,
  closeModal,
  confirmAction,
  commitButton,
  numberField,
  editArea,
} from "./kit.js";
import { icon } from "./icons.js";
import { today, shift, monday, pretty, validDay, slots, capitalize, round } from "./dates.js";

const samples = [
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

const symbols = { breakfast: "sun", lunch: "bowl", dinner: "utensils", snack: "heart" };
const nutrientLabels = {
  kcal: "Calories (kcal)",
  protein: "Protein (g)",
  carbs: "Carbs (g)",
  fat: "Fat (g)",
};
const numeric = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 6 });
const fmt = (n) => numeric.format(n);
const portion = (n) => `${fmt(n)} serving${n === 1 ? "" : "s"}`;
const countMeals = (n) => `${n} meal${n === 1 ? "" : "s"}`;
const weekOf = (day) => Array.from({ length: 7 }, (_, i) => shift(monday(day), i));
const sameMeal = (a, b) =>
  a.name.trim().toLowerCase() === b.name.trim().toLowerCase() && a.slot === b.slot;
const logKey = (item) => "Planned meal " + item.id;
const glyph = (slot) => box("meal-glyph meal-" + slot, icon(symbols[slot], 19));
const perServing = (item) => `${fmt(item.kcal)} kcal per serving`;
const visibleDate = (day) => pretty(day, { month: "short", day: "numeric", year: "numeric" });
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
const asMeal = (item, day) => ({ ...mealFields(item), kind: "meal", day });
const asRecipe = (item) => ({ ...mealFields(item), kind: "recipe" });

function totals(items) {
  const sums = { kcal: 0, protein: 0, carbs: 0, fat: 0 };
  for (const item of items) {
    for (const key of Object.keys(sums)) sums[key] += item[key] * item.servings;
  }
  for (const key of Object.keys(sums))
    sums[key] = key === "kcal" ? Math.round(sums[key]) : round(sums[key]);
  return sums;
}

function nutrition(amounts) {
  const { kcal, protein, carbs, fat } = amounts;
  return box(
    "meal-values",
    make("strong", "", fmt(kcal) + " kcal"),
    ...[
      ["Protein", protein],
      ["Carbs", carbs],
      ["Fat", fat],
    ].map(([label, value]) => make("span", "", label + " " + fmt(value) + " g")),
  );
}

function dateInput(day) {
  return Object.assign(input("", day, "date"), { min: "0100-01-01", max: "9998-12-31", required: true });
}
function servingsInput(n = 1) {
  return numberField(n, 0.25, 100, "any");
}
function divider(text) {
  return box("meal-subtitle", title(text), make("hr"));
}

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
function ingredient(line) {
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

function groceries(meals) {
  const items = new Map();
  for (const meal of meals) {
    for (const original of meal.ingredients.split(/\r?\n/)) {
      const text = original.trim().replace(/\s+/g, " ");
      if (!text) continue;
      const { label, value } = ingredient(text);
      const key = (value === null ? "plain/" : "scaled/") + label;
      const item = items.get(key) || { label, scaled: value !== null, quantity: 0, days: new Set() };
      item.quantity += (value ?? 1) * meal.servings;
      item.days.add(meal.day);
      items.set(key, item);
    }
  }
  return [...items.values()].map(({ label, scaled, quantity, days }) => ({
    name: scaled
      ? `${fmt(quantity)} ${label}`
      : quantity === 1
        ? label
        : `${label} × ${portion(quantity)}`,
    days: [...days].sort(),
  }));
}

// A late response must never dismiss an unrelated dialog opened after this one.
function commit(label, action, success, buttonIcon = "check", cls = "primary") {
  const button = commitButton(
    label,
    buttonIcon,
    async () => {
      const result = await action();
      if (result === false || !button.isConnected) return;
      closeModal();
      if (success) toast(typeof success === "function" ? success() : success);
    },
    cls,
  );
  return button;
}

async function removeItem(ctx, item) {
  const recipe = item.kind === "recipe";
  const label = recipe ? "Delete recipe" : "Remove meal";
  const suffix = recipe
    ? "Meals already added to your plan stay in place."
    : "This leaves any food log unchanged.";
  if (await confirmAction(label + "?", stack(heading(item.name), para(suffix)), label, "danger")) {
    await ctx.remove([item.id]);
    toast(recipe ? "Recipe deleted." : "Meal removed from the plan.");
  }
}

function weekBar(ctx, toggle = null) {
  const start = ctx.week[0],
    end = ctx.week[6];
  const from = pretty(start, {
    month: "short",
    day: "numeric",
    year: start.slice(0, 4) === end.slice(0, 4) ? undefined : "numeric",
  });
  const picker = dateInput(ctx.day);
  picker.setAttribute("aria-label", "Go to date");
  picker.onchange = () => {
    if (validDay(picker.value)) ctx.navigate(picker.value);
  };
  function moveWeek(offset, arrowIcon, label) {
    const next = shift(ctx.day, offset);
    const button = tool(label, arrowIcon, () => ctx.navigate(next));
    button.disabled = !validDay(next);
    return button;
  }
  return box(
    "meal-week-bar",
    row(
      moveWeek(-7, "left", "Previous week"),
      heading(from + " – " + visibleDate(end)),
      moveWeek(7, "right", "Next week"),
    ),
    row(
      btn("Today", null, () => ctx.navigate(today()), "subtle"),
      picker,
      toggle,
    ),
  );
}

function dayStrip(ctx) {
  const days = box("meal-days");
  days.setAttribute("role", "group");
  days.setAttribute("aria-label", "Days in the selected week");
  for (const day of ctx.week) {
    const meals = ctx.planned.filter((item) => item.day === day);
    const button = btn(null, null, () => ctx.navigate(day), "meal-day");
    const marks = box("meal-marks");
    for (const slot of slots) {
      marks.append(make("i", meals.some((item) => item.slot === slot) ? "meal-" + slot : ""));
    }
    button.append(
      make("span", "", pretty(day, { weekday: "short" })),
      make("strong", "", String(Number(day.slice(-2)))),
      marks,
    );
    button.setAttribute("aria-pressed", String(ctx.day === day));
    button.disabled = !validDay(day);
    button.setAttribute("aria-label", pretty(day) + ", " + countMeals(meals.length) + " planned");
    button.title = pretty(day) + (meals.length ? " · " + meals.map((m) => m.name).join(", ") : "");
    if (day === today()) button.setAttribute("aria-current", "date");
    days.append(button);
  }
  return days;
}

function estimator(ctx, ingredients, nutrients, source) {
  const preview = box("stack meal-estimate-preview");
  preview.setAttribute("aria-live", "polite");
  ingredients.addEventListener("input", () => preview.replaceChildren());
  const estimate = commitButton(
    "Estimate locally",
    "flame",
    async () => {
      const before = ingredients.value;
      const lines = before
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean);
      if (!lines.length || lines.length > 12 || lines.some((line) => /[+]/.test(line))) {
        throw Error("Enter 1 to 12 measured ingredients, one per line.");
      }
      const text = lines.join(" + ");
      if (text.length > 1000)
        throw Error("Shorten the ingredients to 1,000 characters to estimate them.");
      const { items } = await ctx.api("nutrition", { text });
      if (!preview.isConnected || ingredients.value !== before) return;
      const amounts = totals(items.map((item) => ({ ...item, servings: 1 })));
      if (Object.entries(amounts).some(([k, n]) => n > Number(nutrients[k].max))) {
        throw Error("Check the amounts for one serving before using these estimates.");
      }
      const use = btn("Use estimate", "check", () => {
        for (const [key, n] of Object.entries(amounts)) nutrients[key].value = n;
        source.value = items.map((item) => item.source).join(" · ");
        preview.replaceChildren();
        nutrients.kcal.focus();
      });
      preview.replaceChildren(
        heading("Review one serving"),
        nutrition(amounts),
        ...items.map((item) =>
          hint(item.name + " · " + item.serving + " · " + fmt(item.kcal) + " kcal · " + item.source),
        ),
        hint("This updates the per-serving values and source. Check each match and preparation."),
        use,
      );
      preview.scrollIntoView({ block: "nearest" });
    },
    "subtle",
  );
  return box("meal-estimate", estimate, preview);
}

function edit(ctx, { item = null, kind = "meal", slot = null, recipe = null } = {}) {
  const planned = kind === "meal";
  const seed = item || recipe || {};
  const name = Object.assign(input("Meal or recipe name", seed.name), {
    required: true,
    maxLength: 180,
  });
  const date = dateInput(seed.day || ctx.day);
  const period = select(
    slots.map((s) => [s, capitalize(s)]),
    slot || seed.slot || ctx.firstOpen,
  );
  const servings = servingsInput(seed.servings);
  const nutrients = {};
  const values = box("meal-nutrients");
  for (const [key, label] of Object.entries(nutrientLabels)) {
    nutrients[key] = numberField(
      seed[key] ?? 0,
      0,
      key === "kcal" ? 100000 : 10000,
      key === "kcal" ? 1 : "any",
    );
    values.append(field(label, nutrients[key]));
  }
  const ingredients = editArea(seed.ingredients || "", "40 g oats\n120 ml milk", 6000, 4);
  const instructions = editArea(seed.instructions || "", "Preparation steps or a note", 8000);
  const source = Object.assign(input("Optional", seed.source), { maxLength: 512 });
  const favorite = input("", "", "checkbox");
  const form = make("form", "stack meal-editor");
  if (planned && !seed.name) {
    const recipes = [...ctx.recipes, ...samples];
    const picker = select([
      ["", "Choose a recipe"],
      ...recipes.map((r, i) => [String(i), r.name + (r.id ? "" : " · Starter")]),
    ]);
    const choose = field("Start from a recipe", picker);
    picker.onchange = () => {
      if (!picker.value) return;
      const chosen = recipes[Number(picker.value)];
      name.value = chosen.name;
      if (!slot && period.value === ctx.firstOpen) period.value = chosen.slot;
      servings.value = chosen.servings;
      for (const key of Object.keys(nutrients)) nutrients[key].value = chosen[key];
      ingredients.value = chosen.ingredients;
      instructions.value = chosen.instructions;
      source.value = chosen.source;
      choose.hidden = true;
      name.focus();
    };
    // A recipe seeds a blank form and can never overwrite a partially typed dish.
    form.addEventListener("input", (event) => {
      if (![picker, date, period].includes(event.target)) choose.hidden = true;
    });
    form.append(choose);
  }
  const blocks = box("meal-when");
  if (planned) blocks.append(field("Date", date));
  blocks.append(field("Meal", period), field(planned ? "Servings" : "Default servings", servings));
  form.append(
    field("Name", name),
    blocks,
    divider("Per serving"),
    values,
    hint("Enter estimates or leave unknown values at zero."),
    field("Ingredients · one per line", ingredients),
    hint("Start each line with an amount, such as 40 g oats. Grocery quantities scale with servings."),
    estimator(ctx, ingredients, nutrients, source),
    field("Preparation", instructions),
    field("Source", source),
  );
  if (planned && !recipe?.id) form.append(make("label", "meal-tick", favorite, "Also save as a recipe"));
  if (item && ctx.logged.has(logKey(item)))
    form.append(hint("Editing this plan leaves your food log unchanged."));
  const save = commit(
    planned ? (item ? "Save changes" : "Add to plan") : "Save recipe",
    async () => {
      name.value = name.value.trim();
      if (!form.reportValidity()) return false;
      const record = {
        kind,
        name: name.value,
        slot: period.value,
        servings: servings.valueAsNumber,
        ingredients: ingredients.value.trim(),
        instructions: instructions.value.trim(),
        source: source.value.trim(),
      };
      for (const key of Object.keys(nutrients)) record[key] = nutrients[key].valueAsNumber;
      if (item) record.id = item.id;
      if (planned) record.day = date.value;
      const records = [record];
      if (favorite.checked) {
        if (ctx.recipes.some((r) => sameMeal(r, record)))
          throw Error(
            "You already have a recipe with this name and meal. Rename it or uncheck the recipe option.",
          );
        records.push(asRecipe(record));
      }
      await ctx.save(records);
    },
    planned ? () => "Meal saved for " + visibleDate(date.value) + "." : "Recipe saved.",
  );
  form.onsubmit = (e) => {
    e.preventDefault();
    save.click();
  };
  const label = planned ? (item ? "Edit meal" : "Add meal") : item ? "Edit recipe" : "New recipe";
  modal(label, form, [btn("Cancel", null, closeModal), save], "wide meal-dialog");
  if (!seed.name) name.focus();
}

function logMeal(ctx, item) {
  const previous = ctx.logged.get(logKey(item));
  const stored = previous?.serving.match(/^([\d.]+) servings?$/);
  const actual = servingsInput(stored ? Number(stored[1]) : item.servings);
  const date = dateInput(previous?.day || (item.day > today() ? today() : item.day));
  date.max = today();
  const preview = box("meal-log-preview");
  const update = () => {
    if (!actual.validity.valid) {
      preview.replaceChildren(hint("Enter between 0.25 and 100 servings."));
      return;
    }
    preview.replaceChildren(nutrition(totals([{ ...item, servings: actual.valueAsNumber }])));
  };
  actual.oninput = update;
  update();
  const body = stack(
    row(
      glyph(item.slot),
      box(
        "grow",
        heading(item.name),
        hint(capitalize(item.slot) + " · Planned for " + visibleDate(item.day)),
      ),
    ),
    previous
      ? para(
          `Already logged on ${visibleDate(previous.day)} for ${fmt(previous.kcal)} kcal. Saving replaces that entry.`,
        )
      : para("Review the amount you actually ate before adding it to Nutrition."),
    box("pair", field("Date eaten", date), field("Servings eaten", actual)),
    title("Estimated nutrition"),
    preview,
    hint("Adjusting this log leaves the meal plan unchanged."),
  );
  const save = commit(
    previous ? "Update log" : "Add to food log",
    async () => {
      if (!actual.reportValidity() || !date.reportValidity()) return false;
      const servings = actual.valueAsNumber;
      const amounts = totals([{ ...item, servings }]);
      if (Object.entries(amounts).some(([key, n]) => n > (key === "kcal" ? 100000 : 10000))) {
        throw Error("These totals are too high. Check the portion and per-serving estimates.");
      }
      const record = {
        day: date.value,
        kind: "food",
        slot: item.slot,
        name: item.name,
        serving: servings + (servings === 1 ? " serving" : " servings"),
        source: "Meal plan",
        note: logKey(item),
        ...amounts,
      };
      if (previous) record.id = previous.id;
      await ctx.save([record]);
    },
    previous ? "Food log updated." : "Added to Nutrition.",
  );
  modal(
    previous ? "Update logged meal" : "Log meal",
    body,
    [btn("Cancel", null, closeModal), save],
    "meal-dialog",
  );
}

function repeat(ctx, items) {
  const anchor = dateInput(ctx.day);
  const first = shift(ctx.day, -28),
    last = shift(ctx.day, 28);
  if (validDay(first)) anchor.min = first;
  if (validDay(last)) anchor.max = last;
  const chooser = box("meal-days meal-copy-days");
  const report = hint();
  const selected = new Set();
  let additions = [];
  const submit = commit(
    "Copy meals",
    async () => {
      if (!anchor.reportValidity() || !additions.length) return false;
      await ctx.save(additions);
    },
    "Meals copied to your plan.",
    "copy",
  );
  function refresh() {
    let skipped = 0;
    additions = [];
    for (const day of Array.from(selected).sort()) {
      for (const item of items) {
        if (ctx.allMeals.some((m) => m.day === day && sameMeal(m, item))) skipped++;
        else additions.push(asMeal(item, day));
      }
    }
    const tooMany =
      additions.length > 64 || new TextEncoder().encode(JSON.stringify(additions)).length > 500000;
    submit.disabled = !additions.length || tooMany;
    report.textContent = tooMany
      ? "Select fewer dates. One copy can include up to 64 meals and 500 KB of details."
      : selected.size
        ? `${countMeals(additions.length)} to add. ${skipped ? skipped + " already planned and skipped." : ""}`
        : "Select one or more destination days.";
    for (const button of chooser.children)
      button.setAttribute("aria-pressed", String(selected.has(button.dataset.day)));
  }
  function draw() {
    chooser.replaceChildren();
    selected.clear();
    if (!anchor.validity.valid || !validDay(anchor.value)) {
      refresh();
      return;
    }
    for (const day of weekOf(anchor.value)) {
      const button = btn(
        null,
        null,
        () => {
          if (selected.has(day)) selected.delete(day);
          else selected.add(day);
          refresh();
        },
        "meal-day",
      );
      button.dataset.day = day;
      button.disabled = day === ctx.day || !validDay(day);
      button.append(
        make("span", "", pretty(day, { weekday: "short" })),
        make("strong", "", Number(day.slice(-2))),
      );
      button.setAttribute("aria-label", "Copy to " + pretty(day));
      chooser.append(button);
    }
    refresh();
  }
  anchor.onchange = draw;
  draw();
  const all = btn(
    "Select all",
    null,
    () => {
      for (const b of chooser.children) if (!b.disabled) selected.add(b.dataset.day);
      refresh();
    },
    "subtle",
  );
  const body = stack(
    heading(items.length === 1 ? items[0].name : countMeals(items.length) + " from " + pretty(ctx.day)),
    field("Week containing", anchor),
    row(title("Destination days"), all),
    chooser,
    hint("Choose a week within 28 days. A matching name and meal slot on the same day is skipped."),
    report,
  );
  modal(
    items.length === 1 ? "Repeat meal" : "Copy day",
    body,
    [btn("Cancel", null, closeModal), submit],
    "wide meal-dialog",
  );
}

function details(ctx, item) {
  const recipe = item.kind === "recipe";
  const sample = !item.id;
  const logged = ctx.logged.has(logKey(item));
  const body = stack(
    row(
      glyph(item.slot),
      box(
        "grow",
        heading(item.name),
        hint(capitalize(item.slot) + (recipe ? "" : " · " + visibleDate(item.day))),
      ),
    ),
    title(recipe ? "Per serving" : "For " + portion(item.servings)),
    nutrition(totals([{ ...item, servings: recipe ? 1 : item.servings }])),
  );
  const ingredients = groceries([{ ...item, servings: recipe ? 1 : item.servings }]);
  if (ingredients.length)
    body.append(
      divider("Ingredients"),
      make("ul", "meal-ingredients", ...ingredients.map((i) => make("li", "", i.name))),
    );
  if (item.instructions) body.append(divider("Preparation"), para(item.instructions));
  if (item.source) body.append(hint("Source · " + item.source));
  const actions = [];
  if (!sample)
    actions.push(tool(recipe ? "Delete recipe" : "Remove meal", "trash", () => removeItem(ctx, item)));
  actions.push(spacer());
  const saved = ctx.recipes.some((r) => sameMeal(r, item));
  if (recipe) {
    if (sample)
      actions.push(btn("Adapt recipe", "edit", () => edit(ctx, { kind: "recipe", recipe: item })));
    else actions.push(btn("Edit recipe", "edit", () => edit(ctx, { kind: "recipe", item })));
    actions.push(btn("Add to plan", "plus", () => edit(ctx, { recipe: item }), "primary"));
  } else {
    body.append(
      row(
        btn("Repeat", "copy", () => repeat(ctx, [item]), "subtle"),
        saved
          ? chip("In recipes", "good")
          : commit(
              "Save recipe",
              () => ctx.save([asRecipe(item)]),
              "Saved to recipes.",
              "heart",
              "subtle",
            ),
      ),
    );
    actions.push(btn("Edit or move", "edit", () => edit(ctx, { item })));
    actions.push(
      btn(
        logged ? "Update log" : "Log meal",
        logged ? "check" : "plus",
        () => logMeal(ctx, item),
        "primary",
      ),
    );
  }
  modal(recipe ? "Recipe" : "Planned meal", body, actions, "wide meal-dialog");
}

function dailyTotals(ctx) {
  const amounts = totals(ctx.selected);
  const goal = ctx.goals.kcal;
  const energy = box(
    "meal-energy",
    make("strong", "", fmt(amounts.kcal)),
    make("span", "", goal ? `of ${fmt(goal)} kcal` : "kcal"),
  );
  const card = box(
    "card stack meal-total",
    row(heading("Planned nutrition"), icon("flame", 19)),
    energy,
  );
  if (goal) {
    const bar = Object.assign(make("progress"), { max: goal, value: amounts.kcal });
    bar.setAttribute("aria-label", "Planned calories compared with your goal");
    card.append(bar);
  }
  const macros = box("meal-macros");
  for (const key of ["protein", "carbs", "fat"]) {
    macros.append(
      box("meal-macro", make("span", "", capitalize(key)), make("strong", "", fmt(amounts[key]) + " g")),
    );
  }
  card.append(
    macros,
    hint("Estimates use your planned servings. Only logged meals count in Nutrition."),
  );
  return card;
}

function agenda(ctx) {
  const headingDate = pretty(ctx.day, { weekday: "long", month: "short", day: "numeric" });
  const copy = ctx.selected.length
    ? btn("Copy day", "copy", () => repeat(ctx, ctx.selected), "subtle")
    : null;
  const day = box("card meal-agenda", row(heading(headingDate), copy));
  for (const slot of slots) {
    const items = ctx.selected.filter((item) => item.slot === slot);
    const add = btn("Add", "plus", () => edit(ctx, { slot }), "meal-add");
    add.setAttribute("aria-label", "Add " + slot);
    const slotGroup = box("meal-slot", row(glyph(slot), box("grow", heading(capitalize(slot))), add));
    for (const item of items) {
      const logged = ctx.logged.has(logKey(item));
      const detail = btn("", null, () => details(ctx, item), "meal-detail");
      detail.append(
        box(
          "grow",
          make("strong", "", item.name),
          hint(portion(item.servings) + " · " + fmt(totals([item]).kcal) + " kcal"),
        ),
        icon("right", 14),
      );
      const log = btn(
        logged ? "Logged" : "Log",
        logged ? "check" : "plus",
        () => logMeal(ctx, item),
        "meal-log" + (logged ? " logged" : ""),
      );
      log.setAttribute("aria-label", (logged ? "Update log for " : "Log ") + item.name);
      slotGroup.append(box("meal-entry", detail, log));
    }
    day.append(slotGroup);
  }
  return day;
}

function quickRecipes(ctx) {
  const list = ctx.recipes.length ? ctx.recipes : samples;
  const recipeShortcuts = box(
    "card meal-shortcuts",
    row(
      heading(ctx.recipes.length ? "Saved recipes" : "Starter recipes"),
      btn("View all", "right", () => ctx.show("recipes"), "subtle"),
    ),
  );
  for (const item of list.slice(0, 3)) {
    const open = btn("", null, () => edit(ctx, { recipe: item }), "meal-quick");
    open.append(
      glyph(item.slot),
      box("grow", make("strong", "truncate", item.name), hint(perServing(item))),
      icon("plus", 16),
    );
    open.title = "Plan " + item.name;
    recipeShortcuts.append(open);
  }
  return recipeShortcuts;
}

function plan(ctx) {
  return box(
    "stack",
    box(
      "card stack meal-week",
      weekBar(
        ctx,
        btn("Overview", "stack", () => ctx.show("overview"), "subtle"),
      ),
      dayStrip(ctx),
    ),
    box("meal-board", agenda(ctx), stack(dailyTotals(ctx), quickRecipes(ctx))),
  );
}

function overview(ctx) {
  const grid = box("card meal-overview");
  const labels = box(
    "meal-line meal-line-head",
    make("span", "", "Date"),
    ...slots.map((slot) => make("span", "meal-" + slot, icon(symbols[slot], 15), capitalize(slot))),
    make("span", "", "Kcal"),
  );
  grid.append(labels);
  for (const day of ctx.week) {
    const meals = ctx.planned.filter((m) => m.day === day);
    const line = btn(
      "",
      null,
      () => {
        ctx.show("week");
        ctx.navigate(day);
      },
      "meal-line",
    );
    line.disabled = !validDay(day);
    line.title = "Open " + pretty(day);
    if (day === ctx.day) line.classList.add("selected");
    line.append(make("strong", "", pretty(day)));
    for (const slot of slots) {
      const names = meals.filter((m) => m.slot === slot).map((m) => m.name);
      const entry = make(
        "span",
        "meal-cell",
        make("small", "", capitalize(slot)),
        names.join(" · ") || "—",
      );
      if (!names.length) entry.classList.add("vacant");
      line.append(entry);
    }
    line.append(make("strong", "meal-line-kcal", fmt(totals(meals).kcal), make("small", "", " kcal")));
    grid.append(line);
  }
  const card = box(
    "card meal-week",
    weekBar(
      ctx,
      btn("Day view", "calendar", () => ctx.show("week"), "subtle"),
    ),
  );
  return stack(card, grid);
}

function recipeShelf(ctx) {
  const body = stack();
  const search = input("Search by name or ingredient", "", "search");
  search.setAttribute("aria-label", "Search recipes");
  const grid = stack();
  body.append(
    box(
      "meal-search",
      search,
      btn("New recipe", "plus", () => edit(ctx, { kind: "recipe" })),
    ),
    grid,
  );
  const display = () => {
    grid.replaceChildren();
    const term = search.value.trim().toLowerCase();
    function shelf(name, recipes) {
      const matches = recipes.filter((r) => (r.name + " " + r.ingredients).toLowerCase().includes(term));
      if (!matches.length) return;
      const cards = box("meal-recipes");
      for (const item of matches) {
        const summary = box("grow", heading(item.name), hint(perServing(item)));
        const view = btn("View recipe", null, () => details(ctx, item), "subtle");
        const add = btn("Add to plan", "plus", () => edit(ctx, { recipe: item }), "secondary");
        cards.append(
          box(
            "card stack meal-recipe",
            row(glyph(item.slot), chip(capitalize(item.slot))),
            summary,
            make(
              "p",
              "meal-preview",
              item.ingredients.trim().split(/\r?\n/).filter(Boolean).join(" · "),
            ),
            row(view, add),
          ),
        );
      }
      grid.append(heading(name), cards);
    }
    shelf("Saved recipes", ctx.recipes);
    shelf("Starter recipes", samples);
    if (!grid.childElementCount) grid.append(para("No recipes match that search."));
    else
      grid.append(
        hint("Nutrition values are estimates. Check ingredients and allergens before using a recipe."),
      );
  };
  search.oninput = display;
  display();
  return body;
}

function groceryList(ctx) {
  const items = groceries(ctx.planned);
  const checked = new Map(
    ctx.entries.filter((x) => x.kind === "grocery" && x.day === ctx.week[0]).map((x) => [x.name, x.id]),
  );
  const count = items.filter((x) => checked.has(x.name)).length;
  const list = box("card stack meal-list");
  const reset = btn(
    "Clear checks",
    null,
    async () => {
      if (
        !(await confirmAction(
          "Clear grocery checks?",
          para(
            "This removes all grocery checks for this week, including earlier quantities. Your meal plan stays in place.",
          ),
          "Clear checks",
        ))
      )
        return;
      const ids = Array.from(checked.values());
      for (let i = 0; i < ids.length; i += 64) await ctx.remove(ids.slice(i, i + 64));
      toast("Grocery checks cleared.");
    },
    "subtle",
  );
  reset.disabled = checked.size === 0;
  if (!items.length) {
    list.append(
      row(
        glyph("lunch"),
        box(
          "grow",
          heading("Build your list from meals"),
          para("Add ingredients to meals this week and they’ll appear here."),
        ),
      ),
      row(
        btn("Add meal", "plus", () => edit(ctx)),
        checked.size ? reset : null,
      ),
    );
  } else {
    const bar = Object.assign(make("progress"), { max: items.length, value: count });
    bar.setAttribute("aria-label", "Groceries checked");
    list.append(
      row(heading(`${count} of ${items.length} checked`), reset),
      bar,
      hint(
        "Quantities combine matching ingredient lines across this week. Check amounts and units before shopping.",
      ),
    );
    const rows = box("meal-groceries");
    for (const [i, item] of items.entries()) {
      const check = input("", "", "checkbox");
      const id = checked.get(item.name);
      check.checked = Boolean(id);
      check.dataset.index = String(i);
      check.onchange = async () => {
        check.disabled = true;
        try {
          if (check.checked) await ctx.save([{ kind: "grocery", day: ctx.week[0], name: item.name }]);
          else if (id) await ctx.remove([id]);
          ctx.root
            .querySelector(`.meal-groceries input[data-index="${i}"]`)
            ?.focus({ preventScroll: true });
        } catch (error) {
          check.checked = Boolean(id);
          problem(error);
        } finally {
          check.disabled = false;
        }
      };
      rows.append(
        make(
          "label",
          "meal-tick meal-grocery",
          check,
          make("span", "grow", item.name),
          hint(item.days.map((d) => pretty(d, { weekday: "short" })).join(" · ")),
        ),
      );
    }
    list.append(rows);
  }
  return stack(box("card meal-week", weekBar(ctx)), list);
}

export function renderMeals(context) {
  const { root, day, entries } = context;
  const week = weekOf(day);
  const allMeals = entries.filter((e) => e.kind === "meal");
  const planned = allMeals.filter((e) => week.includes(e.day));
  const selected = planned.filter((e) => e.day === day);
  const firstOpen = slots.find((slot) => !selected.some((item) => item.slot === slot)) || "breakfast";
  const recipes = entries
    .filter((e) => e.kind === "recipe")
    .sort((a, b) => a.name.localeCompare(b.name));
  const logged = new Map(
    entries.filter((e) => e.kind === "food" && e.source === "Meal plan").map((e) => [e.note, e]),
  );
  const ctx = { ...context, week, allMeals, planned, selected, firstOpen, recipes, logged, show };
  const views = { week: plan, overview, recipes: recipeShelf, groceries: groceryList };
  function show(active) {
    const tabs = group(
      [
        ["week", "Week", "calendar"],
        ["recipes", "Recipes", "book"],
        ["groceries", "Grocery list", "basket"],
      ],
      active === "overview" ? "week" : active,
      show,
    );
    const head = section(
      "Meal plan",
      countMeals(planned.length) + " planned this week",
      box(
        "meal-actions",
        btn("Add meal", "plus", () => edit(ctx)),
        btn("Plan with AI", "sparkle", () => ctx.suggestMeals({ day, slot: firstOpen }), "primary"),
      ),
    );
    const page = box("stack page meal-layout", head, tabs, views[active](ctx));
    page.dataset.pane = active;
    root.replaceChildren(page);
  }
  show(root.querySelector(".meal-layout")?.dataset.pane || "week");
}
