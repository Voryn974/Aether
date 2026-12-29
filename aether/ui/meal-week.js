// A proposal stays in memory. Only the final review commits new, empty slots.
import {
  $,
  box,
  btn,
  closeModal,
  commitButton,
  editArea,
  field,
  heading,
  hint,
  input,
  make,
  modal,
  notice,
  numberField,
  para,
  row,
  select,
  spacer,
  stack,
  title,
  toast,
} from "./kit.js";
import { capitalize, pretty, shift, slots, validDay } from "./dates.js";
import {
  countMeals,
  concerns,
  emptySlots,
  fmt,
  portion,
  rotateRecipes,
  samples,
  terms,
  totals,
} from "./meal-data.js";
import { groceries } from "./pantry-data.js";
import { listFromModel, modelForm, nutritionFromModel, plain } from "./planner-ai.js";

const symbols = { kcal: "Calories", protein: "Protein", carbs: "Carbs", fat: "Fat" };
const unit = (key) => (key === "kcal" ? "kcal" : "g");
const brief = (day) => pretty(day, { weekday: "short" }) + " " + Number(day.slice(-2));
const check = (checked = false) => Object.assign(input("", "", "checkbox"), { checked });
const labels = (items) => items.map(({ name, servings }) => name + " × " + fmt(servings)).join(" · ");
const safety =
  "Check food labels, ingredient quantities, allergens and preparation. Text matching can miss ingredients and cross-contact.";
const summary = (items) => {
  const n = totals(items);
  return (
    fmt(n.kcal) +
    " kcal · Protein " +
    fmt(n.protein) +
    " g · Carbs " +
    fmt(n.carbs) +
    " g · Fat " +
    fmt(n.fat) +
    " g"
  );
};

export function goalSummary(items, goals, days = 1) {
  const values = totals(items);
  const table = box("meal-comparison");
  for (const [key, label] of Object.entries(symbols)) {
    const value = values[key],
      goal = goals[key] * days;
    const progress = goal ? Object.assign(make("progress"), { max: goal, value }) : null;
    progress?.setAttribute("aria-label", label + " planned compared with your target");
    table.append(
      box(
        "meal-compare",
        hint(label),
        make("strong", "", fmt(value) + " " + unit(key)),
        progress,
        goal ? hint("of " + fmt(goal) + " " + unit(key)) : hint("No target"),
      ),
    );
  }
  return table;
}

export function editPreferences(ctx) {
  const current = ctx.preferences;
  const avoid = Object.assign(input("Milk, sesame, shrimp", current?.avoid), {
    name: "mealAvoid",
    maxLength: 420,
  });
  const prefer = Object.assign(input("Lentils, rice, apples", current?.prefer), {
    name: "mealPrefer",
    maxLength: 420,
  });
  const save = commitButton("Save preferences", "check", async () => {
    const data = { kind: "mealPrefs" };
    for (const [key, control] of [
      ["avoid", avoid],
      ["prefer", prefer],
    ]) {
      const items = control.value
        .split(",")
        .map((v) => v.trim())
        .filter(Boolean);
      if (items.length > 24 || items.some((v) => v.length > 60 || !terms(v).length))
        throw Error("Use up to 24 ingredient names of 1–60 characters per list.");
      data[key] = items.join(", ");
    }
    if (current) data.id = current.id;
    if (data.avoid || data.prefer) await ctx.save([data], current);
    else if (current) await ctx.remove([current.id], current);
    if (save.isConnected) closeModal();
  });
  modal(
    "Meal preferences",
    stack(
      field("Allergies and ingredients to avoid", avoid),
      field("Ingredients you prefer", prefer),
      hint(
        "Use commas between foods. The weekly recipe rotation prioritizes preferred ingredients and skips recognized exclusions. Leave both fields empty to clear.",
      ),
      notice(safety, "shield", "warn"),
      hint("These lists stay in this planner. Each AI draft starts with sharing off."),
    ),
    [btn("Cancel", null, closeModal), save],
    "wide meal-dialog",
  );
}

function choice(value, label, checked) {
  const control = check(checked);
  control.value = value;
  return make("label", "meal-choice", control, label);
}

export function buildWeek(ctx) {
  const days = box(
    "meal-day-options",
    ...ctx.week.map((day) => {
      const label = choice(day, brief(day), validDay(day));
      label.firstChild.disabled = !validDay(day);
      return label;
    }),
  );
  const types = box(
    "meal-slot-options",
    ...slots.map((slot) => choice(slot, capitalize(slot), slot !== "snack")),
  );
  const selected = (group) => [...group.querySelectorAll("input:checked")].map((i) => i.value);
  const quantity = Object.assign(numberField(1, 0.25, 100, 0.25), { name: "weekServings" });
  const recipes = select([
    ["all", "Saved and starter recipes"],
    ["mine", "My saved recipes"],
    ["samples", "Starter recipes"],
  ]);
  recipes.name = "weekRecipes";
  const report = hint();
  report.setAttribute("aria-live", "polite");
  const preferences = ctx.preferences;
  const body = stack(
    heading(pretty(ctx.week[0]) + " – " + pretty(ctx.week[6])),
    title("Days"),
    days,
    title("Meals"),
    types,
    box("pair", field("Servings per meal", quantity), field("Recipe rotation", recipes)),
    box(
      "week-preferences",
      hint("Avoid · " + (preferences?.avoid || "Nothing listed")),
      hint("Prefer · " + (preferences?.prefer || "Nothing listed")),
    ),
    hint(
      "Recipes rotate locally. Set preferences on the Meal plan screen. The AI option lets you choose a model and review what it sees.",
    ),
    report,
  );
  const positions = () => emptySlots(ctx.planned, selected(days), selected(types));
  const local = btn(
    "Use recipes",
    "book",
    () => {
      if (!quantity.reportValidity()) return;
      const options =
        recipes.value === "mine"
          ? ctx.recipes
          : recipes.value === "samples"
            ? samples
            : [...ctx.recipes, ...samples];
      const result = rotateRecipes(
        { recipes: options, preferences },
        positions(),
        quantity.valueAsNumber,
      );
      if (!result.entries.length)
        return toast("No suitable recipes for these slots. Add a recipe or change the selection.");
      reviewWeek(ctx, result.entries, present, result.missing);
    },
    "primary",
  );
  const ai = btn("Use AI", "sparkle", () => {
    if (quantity.reportValidity())
      suggestMeals(ctx, { positions: positions(), servings: quantity.valueAsNumber, back: present });
  });
  function update() {
    const count = positions().length;
    const taken = selected(days).length * selected(types).length - count;
    local.disabled = !count || (recipes.value === "mine" && !ctx.recipes.length);
    ai.disabled = !count || count > 21;
    report.textContent =
      countMeals(count) +
      " open · " +
      taken +
      " occupied slots skipped. " +
      (count > 21
        ? "Select up to 21 slots for AI."
        : local.disabled && count
          ? "No saved recipes. Include starters or choose AI."
          : count
            ? "Review and edit before adding."
            : "Choose at least one empty day and meal slot.");
  }
  body.oninput = update;
  body.onchange = update;
  function present() {
    update();
    modal(
      "Build a week",
      body,
      [btn("Cancel", null, closeModal), spacer(), ai, local],
      "wide meal-dialog",
    );
  }
  present();
}

function generatedMeal(value, position, servings, source) {
  const result = {
    ...position,
    kind: "meal",
    ...nutritionFromModel(value),
    servings,
    ingredients: plain(
      Array.isArray(value.ingredients)
        ? value.ingredients.map((line) => plain(line, 250)).join("\n")
        : value.ingredients,
      6000,
    ),
    instructions: plain(value.instructions, 8000),
    source: ("AI estimate · " + source).replace(/\s+/g, " ").slice(0, 500),
  };
  if (/[\r\n\t]/.test(result.name))
    throw Error("Check the model’s meal names. Use a name on one line.");
  return result;
}

export function suggestMeals(ctx, fixed = null) {
  const format = select(
    [...slots.map((s) => [s, capitalize(s)]), ["day", "Breakfast, lunch and dinner"]],
    ctx.firstOpen,
  );
  const span = select([
    ["1", "One day"],
    ["3", "Three days"],
    ["7", "Seven days"],
  ]);
  const instructions = editArea(
    "",
    "Foods you enjoy, time available, budget and ingredients to avoid…",
    800,
  );
  const servings = numberField(fixed?.servings || 1, 0.25, 100, 0.25);
  const includePrefs = check();
  includePrefs.name = "shareMealPrefs";
  const includeGoals = check();
  includeGoals.name = "shareMealGoals";
  const shared = ctx.preferences;
  const targets = Object.keys(symbols)
    .filter((k) => ctx.goals[k])
    .map((key) => symbols[key] + " " + ctx.goals[key] + " " + unit(key))
    .join(", ");
  const count = hint();
  const body = stack(
    fixed
      ? hint(
          "Selected open slots from " + pretty(ctx.week[0]) + " through " + pretty(ctx.week[6]) + ".",
        )
      : stack(
          hint("Starting " + pretty(ctx.day) + " · Existing meal slots are skipped."),
          box("pair", field("Meals", format), field("Duration", span)),
        ),
    count,
    field("Servings per meal", servings),
    field("Instructions for this request", instructions),
    shared
      ? make("label", "meal-tick", includePrefs, "Include saved preferences and exclusions")
      : null,
    targets ? make("label", "meal-tick", includeGoals, "Include daily goals · " + targets) : null,
    hint(
      "Only selected details enter this prompt. Check exclusions after generation even when sharing is off. Try fewer meals with smaller models.",
    ),
  );
  function positions() {
    if (fixed) return fixed.positions;
    const days = Array.from({ length: Number(span.value) }, (_, i) => shift(ctx.day, i));
    return emptySlots(ctx.allMeals, days, format.value === "day" ? slots.slice(0, 3) : [format.value]);
  }
  const update = () => {
    const n = positions().length;
    count.textContent = n
      ? countMeals(n) + " to draft."
      : "No open slots. Choose a different meal or duration.";
  };
  update();
  body.oninput = update;
  body.onchange = update;
  modelForm(ctx, {
    title: "Plan with AI",
    feature: "nutrition",
    structured: "meal",
    body,
    onCancel: fixed?.back || closeModal,
    prompt: () => {
      if (!servings.checkValidity()) throw Error("Choose between 0.25 and 100 servings.");
      const needed = positions();
      if (!needed.length) throw Error("Choose at least one open meal slot.");
      return [
        "Draft meals in the listed order. Return only a JSON object with an items array containing one object per meal.",
        'Use {"name":"...", "kcal":0, "protein":0, "carbs":0, "fat":0, "ingredients":["amount food"], "instructions":"..."}.',
        "Give 3 to 6 measured ingredients, estimated total calories, grams of protein, carbs and fat and safe preparation in under 40 words. All amounts are for ONE serving.",
        "Meals in order: " + needed.map((m) => m.slot).join(", ") + ".",
        shared &&
          includePrefs.checked &&
          "Saved preferences: " + JSON.stringify({ prefer: shared.prefer, avoid: shared.avoid }),
        targets && includeGoals.checked && "User's daily targets across all meals: " + targets,
        "Additional instructions: " + (instructions.value.trim() || "None supplied."),
      ]
        .filter(Boolean)
        .join("\n");
    },
    review: (text, source, back) => {
      const needed = positions(),
        values = listFromModel(text, 21);
      if (values.length !== needed.length)
        throw Error("Incomplete plan. Try fewer meals or a different model.");
      const entries = values.map((v, i) => generatedMeal(v, needed[i], servings.valueAsNumber, source));
      reviewWeek(ctx, entries, back);
    },
  });
}

function proposalCard(ctx, original, alternatives, changed) {
  const active = check(!concerns(original, ctx.preferences).length);
  active.name = "weeklySelected";
  const name = Object.assign(input("Meal name"), {
    required: true,
    maxLength: 180,
    name: "weeklyName",
  });
  const servings = Object.assign(numberField(1, 0.25, 100, "any"), { name: "weeklyPortions" });
  const ingredients = editArea("", "Amounts per serving, one per line", 6000, 4);
  const steps = editArea("", "Preparation", 8000, 3);
  const numbers = {},
    nutrients = box("meal-nutrients");
  for (const [key, label] of Object.entries(symbols)) {
    const control = numberField(0, 0, key === "kcal" ? 100000 : 10000, key === "kcal" ? 1 : "any");
    control.name = "weekly" + capitalize(key);
    numbers[key] = control;
    nutrients.append(field(label + " (" + unit(key) + ")", control));
  }
  const headingName = make("strong"),
    facts = hint(),
    warning = hint(),
    stale = hint();
  const source = Object.assign(input("Optional"), { maxLength: 512 });
  let measured;
  function noteEstimate() {
    measured = ingredients.value.trim();
    changed();
  }
  warning.classList.add("warn");
  const selectRecipe = select([
    ["", "Change recipe"],
    ...alternatives.map((r, i) => [String(i), r.name]),
  ]);
  const details = make(
    "details",
    "week-fields",
    make("summary", "", "Edit meal"),
    stack(
      alternatives.length ? field("Replace this draft", selectRecipe) : null,
      field("Name", name),
      title("Per serving"),
      nutrients,
      field("Ingredients per serving", ingredients),
      stale,
      ctx.estimator(ctx, ingredients, numbers, source, noteEstimate),
      field("Preparation", steps),
      field("Source", source),
      btn(
        "Restore original",
        "undo",
        () => {
          fill(original);
          changed();
        },
        "subtle",
      ),
    ),
  );
  const card = box(
    "week-card",
    box(
      "row wrap",
      make("label", "meal-tick grow", active, capitalize(original.slot), headingName),
      field("Servings", servings),
    ),
    facts,
    warning,
    details,
  );
  function fill(item) {
    name.value = item.name;
    servings.value = item.servings;
    ingredients.value = item.ingredients;
    steps.value = item.instructions;
    source.value = item.source;
    measured = ingredients.value.trim();
    details.querySelector(".meal-estimate-preview").replaceChildren();
    for (const key of Object.keys(numbers)) numbers[key].value = item[key];
    selectRecipe.value = "";
  }
  fill(original);
  selectRecipe.onchange = () => {
    if (!selectRecipe.value) return;
    fill({
      ...alternatives[Number(selectRecipe.value)],
      servings: servings.valueAsNumber || original.servings,
    });
    changed();
  };
  card.oninput = changed;
  function value() {
    const meal = {
      kind: "meal",
      day: original.day,
      slot: original.slot,
      name: name.value.trim(),
      ingredients: ingredients.value.trim(),
      instructions: steps.value.trim(),
      servings: servings.valueAsNumber,
      source: source.value.trim(),
    };
    for (const [key, el] of Object.entries(numbers)) meal[key] = el.valueAsNumber;
    const flags = concerns(meal, ctx.preferences);
    const invalid =
      !meal.name || ![name, servings, ...Object.values(numbers)].every((el) => el.validity.valid);
    const problem = invalid
      ? "Check the name, servings and nutrient values."
      : flags.length
        ? "Review exclusion · " + flags.join(", ") + ". Edit this dish or leave it out."
        : "";
    headingName.textContent = meal.name;
    facts.textContent = invalid ? "" : summary([meal]);
    warning.textContent = problem;
    warning.hidden = !problem;
    stale.hidden = measured === meal.ingredients;
    stale.textContent = stale.hidden
      ? ""
      : "Ingredients changed. Check the per-serving estimates, source and preparation.";
    card.classList.toggle("excluded", !active.checked);
    return { meal, selected: active.checked, problem };
  }
  return { card, value };
}

function reviewWeek(ctx, entries, back, missing = []) {
  const dates = [...new Set(entries.map((e) => e.day))].sort();
  const current = ctx.allMeals.filter((item) => dates.includes(item.day));
  const choices = [...ctx.recipes, ...samples].filter((r) => !concerns(r, ctx.preferences).length);
  const groups = dates.map((day) => {
    const cards = entries
      .filter((e) => e.day === day)
      .map((e) => proposalCard(ctx, e, choices.filter((r) => r.slot === e.slot).slice(0, 64), update));
    const existing = current.filter((e) => e.day === day);
    const count = make("small");
    const tab = btn("", null, () => open(day), "week-tab");
    tab.append(brief(day), count);
    const goals = box("week-numbers");
    const panel = stack(
      heading(pretty(day)),
      goals,
      existing.length ? hint("Already planned · " + labels(existing)) : null,
      ...cards.map(({ card }) => card),
    );
    return { day, tab, count, goals, panel, cards, existing };
  });
  const warning = hint();
  warning.classList.add("warn");
  warning.setAttribute("role", "status");
  const status = hint();
  const body = stack(
    status,
    box("week-tabs", ...groups.map((g) => g.tab)),
    warning,
    ...groups.map((g) => g.panel),
    missing.length
      ? hint(
          "Skipped " +
            missing.length +
            " open slots without a matching recipe. Add them individually or save more recipes.",
        )
      : null,
    hint(safety),
  );
  const next = btn(
    "Review additions",
    "right",
    () => {
      const selected = update();
      if (selected.length && !next.disabled) confirmWeek(ctx, selected, () => open(shown), open);
    },
    "primary",
  );
  let shown;
  function update() {
    const selected = [],
      issues = [];
    for (const group of groups) {
      const values = group.cards.map((c) => c.value()).filter((v) => v.selected);
      const added = values.map((v) => v.meal);
      const invalid = values.some((v) => v.problem);
      selected.push(...added);
      if (invalid) issues.push(brief(group.day));
      group.tab.classList.toggle("warn", invalid);
      group.count.textContent = added.length + " of " + group.cards.length;
      group.goals.replaceChildren(
        invalid
          ? hint("Correct or exclude the flagged meals.")
          : goalSummary([...group.existing, ...added], ctx.goals),
      );
    }
    status.textContent =
      countMeals(selected.length) + " selected · Daily estimates include existing dishes.";
    warning.textContent = issues.length
      ? "Check the selected meals for " + issues.join(", ") + "."
      : "";
    warning.hidden = !issues.length;
    next.disabled = !selected.length || issues.length > 0;
    return selected;
  }
  function open(day) {
    shown = day;
    for (const g of groups) {
      g.panel.hidden = g.day !== day;
      g.tab.setAttribute("aria-pressed", String(g.day === day));
    }
    update();
    modal(
      "Review suggested meals",
      body,
      [btn("Back", null, back), spacer(), next],
      "wide meal-dialog",
    );
  }
  open(dates[0]);
}

async function commitWeek(ctx, entries, undo) {
  const payload = { entries, confirm: true, undo, preferences: undo ? null : ctx.preferences };
  if (new TextEncoder().encode(JSON.stringify(payload)).length > 500000)
    throw Error("Choose fewer meals or shorten the ingredient and preparation text.");
  const saved = await ctx.api("planner-meal-week", payload);
  await ctx.load();
  return saved.entries;
}

function confirmWeek(ctx, entries, back, open) {
  const dates = [...new Set(entries.map((item) => item.day))];
  const body = stack(
    notice(
      "Review each addition. These meals will appear in Meal plan and Calendar. Your food log and pantry stay unchanged.",
      "calendar",
    ),
    hint(safety),
  );
  for (const day of dates) {
    const additions = entries.filter((item) => item.day === day);
    const existing = ctx.allMeals.filter((item) => item.day === day);
    const section = box(
      "week-confirm",
      row(
        heading(pretty(day)),
        spacer(),
        btn("Edit day", "edit", () => open(day), "subtle"),
      ),
      hint("Day including existing meals · " + summary([...existing, ...additions])),
    );
    for (const item of additions) {
      section.append(
        stack(
          make(
            "strong",
            "",
            capitalize(item.slot) + " · " + item.name + " · " + portion(item.servings),
          ),
          hint(summary([item])),
          para(
            groceries([item])
              .map((entry) => entry.gross)
              .join(" · ") || "No ingredients listed",
          ),
          make(
            "details",
            "",
            make("summary", "", "Preparation and source"),
            para(item.instructions || "No preparation listed."),
            hint(item.source),
          ),
        ),
      );
    }
    body.append(section);
  }
  const add = commitButton("Add " + countMeals(entries.length), "check", async () => {
    const saved = await commitWeek(ctx, entries, false);
    if (!add.isConnected || !$("dialog").open) return;
    const undo = commitButton(
      "Undo additions",
      "undo",
      async () => {
        await commitWeek(ctx, saved, true);
        if (!undo.isConnected) return;
        closeModal();
        toast("Removed the added meals.");
      },
      "subtle",
    );
    modal(
      "Meal plan updated",
      stack(
        heading(countMeals(saved.length) + " added"),
        para(
          "Review actual servings with Log when you eat a meal. You can undo this batch here or edit individual dishes later.",
        ),
      ),
      [
        undo,
        spacer(),
        btn("Open calendar", "calendar", () => {
          closeModal();
          ctx.go("calendar", dates[0]);
        }),
        btn("Done", "check", closeModal, "primary"),
      ],
      "wide meal-dialog",
    );
  });
  modal("Confirm meal plan", body, [btn("Back", null, back), add], "wide meal-dialog");
}
