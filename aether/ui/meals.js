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
import { today, shift, pretty, validDay, slots, capitalize } from "./dates.js";
import {
  asMeal,
  asRecipe,
  concerns,
  countMeals,
  fmt,
  portion,
  samples,
  sameMeal,
  totals,
  weekOf,
} from "./meal-data.js";
import { buildWeek, editPreferences, goalSummary, suggestMeals } from "./meal-week.js";
import { goalsEditor } from "./food.js";
import { editEvent } from "./calendar.js";
import { groceries } from "./pantry-data.js";
import { pantryPage, pantryStatus, stockEditor } from "./pantry.js";

const symbols = { breakfast: "sun", lunch: "bowl", dinner: "utensils", snack: "heart" };
const nutrientLabels = {
  kcal: "Calories (kcal)",
  protein: "Protein (g)",
  carbs: "Carbs (g)",
  fat: "Fat (g)",
};
const logKey = (item) => "Planned meal " + item.id;
const glyph = (slot) => box("meal-glyph meal-" + slot, icon(symbols[slot], 19));
const perServing = (item) => `${fmt(item.kcal)} kcal per serving`;
const visibleDate = (day) => pretty(day, { month: "short", day: "numeric", year: "numeric" });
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

const caution = (item, preferences) => {
  const matches = concerns(item, preferences);
  return matches.length ? "Check your exclusions · " + matches.join(", ") : "";
};

export function logFromCalendar(ctx, item) {
  logMeal(
    {
      ...ctx,
      preferences: ctx.entries.find((e) => e.kind === "mealPrefs"),
    },
    item,
  );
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

function estimator(ctx, ingredients, nutrients, source, onApply) {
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
        if (ingredients.value !== before) return toast("Estimate the current ingredients again.");
        for (const [key, n] of Object.entries(amounts)) nutrients[key].value = n;
        source.value = items.map((item) => item.source).join(" · ");
        preview.replaceChildren();
        onApply?.();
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
  const allergy = make("div", "hint warn");
  const check = () => {
    allergy.textContent = caution(
      { name: name.value, ingredients: ingredients.value, instructions: instructions.value },
      ctx.preferences,
    );
    allergy.hidden = !allergy.textContent;
  };
  form.addEventListener("input", check);
  check();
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
      check();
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
    allergy,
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
  const count = Number(stored?.[1]);
  const eaten = count >= 0.25 && count <= 100 ? count : null;
  // A log is a record of what was eaten. Later edits to its plan, or to the
  // log itself, must not be replaced unless the user asks for the plan's values.
  const changed =
    !!previous &&
    (eaten === null ||
      previous.name !== item.name ||
      previous.slot !== item.slot ||
      Object.entries(totals([{ ...item, servings: eaten }])).some(([key, n]) => n !== previous[key]));
  const current = input("", "", "checkbox");
  const keep = () => changed && !current.checked;
  const actual = servingsInput(eaten ?? item.servings);
  const date = dateInput(previous?.day || (item.day > today() ? today() : item.day));
  date.max = today();
  function amounts() {
    const servings = actual.valueAsNumber;
    if (!keep()) return totals([{ ...item, servings }]);
    const { kcal, protein, carbs, fat } = previous;
    const saved = { kcal, protein, carbs, fat };
    if (eaten === null || servings === eaten) return saved;
    return totals([{ ...saved, servings: servings / eaten }]);
  }
  const preview = box("meal-log-preview");
  const update = () => {
    // A portion described in words has no serving count to scale.
    actual.disabled = keep() && eaten === null;
    if (!actual.disabled && !actual.validity.valid) {
      preview.replaceChildren(hint("Enter between 0.25 and 100 servings."));
      return;
    }
    preview.replaceChildren(nutrition(amounts()));
  };
  actual.oninput = update;
  current.onchange = update;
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
    changed
      ? stack(
          hint(
            "This log and the meal plan now differ. The log keeps its own values" +
              (eaten === null ? ` and portion, “${previous.serving || "not specified"}”,` : "") +
              " unless you choose otherwise.",
          ),
          make("label", "meal-tick", current, "Use the meal plan’s current values"),
        )
      : null,
    caution(item, ctx.preferences) ? make("div", "warn", caution(item, ctx.preferences)) : null,
    title("Estimated nutrition"),
    preview,
    hint("Adjusting this log leaves the meal plan unchanged."),
  );
  const save = commit(
    previous ? "Update log" : "Add to food log",
    async () => {
      if (!actual.reportValidity() || !date.reportValidity()) return false;
      const servings = actual.valueAsNumber;
      const nutrients = amounts();
      if (Object.entries(nutrients).some(([key, n]) => n > (key === "kcal" ? 100000 : 10000))) {
        throw Error("These totals are too high. Check the portion and per-serving estimates.");
      }
      const record = {
        day: date.value,
        kind: "food",
        slot: keep() ? previous.slot : item.slot,
        name: keep() ? previous.name : item.name,
        serving:
          keep() && eaten === null
            ? previous.serving
            : servings + (servings === 1 ? " serving" : " servings"),
        source: "Meal plan",
        note: logKey(item),
        ...nutrients,
      };
      if (previous) record.id = previous.id;
      await ctx.save([record], previous);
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
  const warning = caution(item, ctx.preferences);
  if (warning) body.append(make("p", "warn", warning));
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
      box(
        "row wrap",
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
        btn(
          "Schedule prep",
          "clock",
          () =>
            editEvent(ctx, {
              name: ("Prepare " + item.name).slice(0, 180),
              day: item.day,
              note: (portion(item.servings) + "\n" + ingredients.map((i) => i.name).join("\n")).slice(
                0,
                2000,
              ),
            }),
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
  const amounts = totals(ctx.dailyPlan);
  const goal = ctx.goals.kcal;
  const energy = box(
    "meal-energy",
    make("strong", "", fmt(amounts.kcal)),
    make("span", "", goal ? `of ${fmt(goal)} kcal` : "kcal"),
  );
  const card = box(
    "card stack meal-total",
    row(
      heading("Planned nutrition"),
      spacer(),
      tool("Edit daily goals", "sliders", () => goalsEditor(ctx)),
    ),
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
      box(
        "meal-macro",
        make("span", "", capitalize(key)),
        make("strong", "", fmt(amounts[key]) + " g"),
        ctx.goals[key] ? hint("of " + fmt(ctx.goals[key]) + " g") : null,
      ),
    );
  }
  card.append(
    macros,
    hint("Estimates use your planned servings. Only logged meals count in Nutrition."),
    box(
      "row wrap",
      btn("Preferences", "heart", () => editPreferences(ctx), "subtle"),
      btn("Nutrition", "utensils", () => ctx.go("food", ctx.day), "subtle"),
    ),
  );
  return card;
}

function agenda(ctx) {
  const headingDate = pretty(ctx.day, { weekday: "long", month: "short", day: "numeric" });
  const copy = ctx.dailyPlan.length
    ? btn("Copy day", "copy", () => repeat(ctx, ctx.dailyPlan), "subtle")
    : null;
  const day = box("card meal-agenda", row(heading(headingDate), copy));
  for (const slot of slots) {
    const items = ctx.dailyPlan.filter((item) => item.slot === slot);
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
          caution(item, ctx.preferences)
            ? make("div", "hint warn", caution(item, ctx.preferences))
            : null,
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
  return stack(
    card,
    box(
      "card stack",
      box(
        "row wrap",
        heading("Seven-day totals"),
        spacer(),
        btn("Daily goals", "sliders", () => goalsEditor(ctx), "subtle"),
        btn("Open calendar", "calendar", () => ctx.go("calendar", ctx.day), "subtle"),
      ),
      goalSummary(ctx.planned, ctx.goals, 7),
      hint(
        "Planned servings compared with seven days of your goals. Unfilled slots and missing values count as zero.",
      ),
    ),
    grid,
  );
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
  const summary = groceries(ctx.planned, ctx.pantry);
  const items = summary.filter((item) => !item.supplied);
  const covered = summary.filter((item) => item.supplied);
  const { old, soon } = pantryStatus(ctx);
  const checked = new Map(
    ctx.entries.filter((x) => x.kind === "grocery" && x.day === ctx.week[0]).map((x) => [x.name, x.id]),
  );
  const count = items.filter((x) => checked.has(x.checkKey)).length;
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
  if (!summary.length) {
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
    const bar = Object.assign(make("progress"), {
      max: items.length || 1,
      value: items.length ? count : 1,
    });
    bar.setAttribute("aria-label", "Groceries checked");
    list.append(
      box(
        "row wrap",
        heading(items.length ? `${count} of ${items.length} checked` : "Covered by your pantry"),
        spacer(),
        reset,
      ),
      bar,
      hint(
        "This week’s ingredients, less matching stock. Check quantities before shopping. Checking a line leaves pantry stock unchanged.",
      ),
      box(
        "row wrap",
        btn("Manage pantry", "cube", () => ctx.show("pantry"), "subtle"),
        old ? make("span", "warn", old + " expired") : null,
        soon ? make("span", "warn", soon + " expiring soon") : null,
      ),
    );
    const rows = box("meal-groceries");
    for (const [i, item] of items.entries()) {
      const check = input("", "", "checkbox");
      const id = checked.get(item.checkKey);
      check.checked = Boolean(id);
      check.dataset.index = String(i);
      check.onchange = async () => {
        check.disabled = true;
        try {
          if (check.checked)
            await ctx.save([{ kind: "grocery", day: ctx.week[0], name: item.checkKey }]);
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
      const label = make("span", "grow", item.name);
      if (item.covered)
        label.append(
          make("small", "pantry-credit", item.covered + " on hand · " + item.gross + " planned"),
        );
      const add = item.stock
        ? tool("Add pantry stock for " + item.stock.name, "plus", () => stockEditor(ctx, item.stock))
        : null;
      rows.append(
        box(
          "row meal-shopping-row",
          make(
            "label",
            "meal-tick meal-grocery grow",
            check,
            label,
            hint(item.days.map((d) => pretty(d, { weekday: "short" })).join(" · ")),
          ),
          add,
        ),
      );
    }
    if (items.length) list.append(rows);
    if (covered.length)
      list.append(
        divider("In pantry · " + covered.length),
        ...covered.map((item) =>
          row(
            icon("check", 16),
            make("span", "grow", item.gross),
            hint(item.days.map((d) => pretty(d, { weekday: "short" })).join(" · ")),
          ),
        ),
      );
    list.append(
      hint(
        "The plus beside a measured item opens a stock form. Stock is counted once within this week’s forecast. Update it before planning another week.",
      ),
    );
  }
  return stack(box("card meal-week", weekBar(ctx)), list);
}

export function renderMeals(context) {
  const { root, day, entries } = context;
  const week = weekOf(day);
  const allMeals = entries.filter((e) => e.kind === "meal");
  const planned = allMeals.filter((e) => week.includes(e.day));
  const dailyPlan = planned.filter((e) => e.day === day);
  const firstOpen = slots.find((slot) => !dailyPlan.some((item) => item.slot === slot)) || "breakfast";
  const recipes = entries
    .filter((e) => e.kind === "recipe")
    .sort((a, b) => a.name.localeCompare(b.name));
  const pantry = entries.filter((e) => e.kind === "pantry");
  const preferences = entries.find((e) => e.kind === "mealPrefs") || null;
  const ctx = {
    ...context,
    week,
    allMeals,
    planned,
    dailyPlan,
    firstOpen,
    recipes,
    pantry,
    preferences,
    show,
    estimator,
  };
  const views = {
    week: plan,
    overview,
    recipes: recipeShelf,
    groceries: groceryList,
    pantry: pantryPage,
  };
  function show(active) {
    const tabs = group(
      [
        ["week", "Week", "calendar"],
        ["recipes", "Recipes", "book"],
        ["groceries", "Grocery list", "basket"],
        ["pantry", "Pantry", "cube"],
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
        btn("Plan with AI", "sparkle", () => suggestMeals(ctx)),
        btn("Build week", "calendar", () => buildWeek(ctx), "primary"),
      ),
    );
    const page = box("stack page meal-layout", head, tabs, views[active](ctx));
    page.dataset.pane = active;
    root.replaceChildren(page);
  }
  show(root.querySelector(".meal-layout")?.dataset.pane || "week");
}
