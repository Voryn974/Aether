import {
  make,
  box,
  row,
  stack,
  hint,
  heading,
  chip,
  spacer,
  btn,
  tool,
  field,
  input,
  select,
  section,
  notice,
  toast,
  modal,
  closeModal,
  confirmAction,
  commitButton,
  numberField,
  requireValid,
} from "./kit.js";
import {
  today,
  pretty,
  shift,
  amount,
  toMl,
  slots,
  capitalize,
  round,
  validDay,
  waterSummary,
} from "./dates.js";
import { closeAfterSave, dateStepper, waterGlass } from "./planner.js";
import { modelForm, listFromModel, plain, nutritionFromModel } from "./planner-ai.js";
import { icon } from "./icons.js";

const nutrients = { kcal: "Calories", protein: "Protein", carbs: "Carbs", fat: "Fat" };
const unitName = (unit) => (unit === "oz" ? "fl oz" : "ml");
const slotOptions = slots.map((s) => [s, capitalize(s)]);
function nowSlot() {
  const hour = new Date().getHours();
  return hour < 11 ? "breakfast" : hour < 15 ? "lunch" : hour < 18 ? "snack" : "dinner";
}
function total(rows, key) {
  return round(rows.reduce((n, f) => n + f[key], 0));
}
function prettyAmount(v, key) {
  return v.toLocaleString("en-US") + (key === "kcal" ? " kcal" : " g");
}
function numericMacros(item) {
  const inputs = {};
  const view = box("macro-fields");
  for (const [k, name] of Object.entries(nutrients)) {
    const n = numberField(item[k] ?? 0, 0, k === "kcal" ? 100000 : 10000, k === "kcal" ? 1 : "any");
    n.dataset.nutrient = k;
    inputs[k] = n;
    view.append(field(name + (k === "kcal" ? " (kcal)" : " (g)"), n));
  }
  return { inputs, view };
}
const isLinked = (f) => f.source === "Meal plan" && /^Planned meal [a-f0-9]{32}$/.test(f.note);

function dateField(day) {
  return Object.assign(input("", day > today() ? "" : day, "date"), {
    required: true,
    min: "0100-01-01",
    max: today(),
  });
}

// A change of display unit should never change the amount in storage. An
// explicit but unreadable portion stays blank until the user enters a value.
function waterFields(initialUnit, initialMl, limit = 10000) {
  const unit = select(
    [
      ["oz", "US fl oz"],
      ["ml", "Milliliters"],
    ],
    initialUnit,
  );
  let ml = initialMl;
  const quantity = numberField(ml == null ? "" : amount(ml, unit.value), 0.01, limit, "any");
  quantity.id = "water-quantity";
  quantity.oninput = () => {
    ml = quantity.value === "" ? null : toMl(quantity.valueAsNumber, unit.value);
  };
  unit.onchange = () => {
    quantity.value = ml == null ? "" : amount(ml, unit.value);
  };
  function volume() {
    if (!Number.isInteger(ml) || ml < 1 || ml > limit)
      throw Error("Enter between 1 and " + limit.toLocaleString() + " ml of water.");
    return ml;
  }
  return { quantity, unit, volume };
}
export function goalsEditor(ctx) {
  const { unit, quantity: water, volume } = waterFields(ctx.goals.unit, ctx.goals.water, 20000);
  const { view, inputs } = numericMacros(ctx.goals);
  const save = commitButton("Save goals", "check", async () => {
    if (!requireValid(water, Object.values(inputs))) return;
    const values = { unit: unit.value, water: volume() };
    for (const [k, v] of Object.entries(inputs)) {
      if (!Number.isInteger(v.valueAsNumber)) return toast("Use whole numbers for daily goals.");
      values[k] = v.valueAsNumber;
    }
    await ctx.api("planner-goals", values);
    if (save.isConnected) closeModal();
    await ctx.load();
  });
  modal(
    "Daily goals",
    stack(
      box("pair", field("Water", water), field("Display unit", unit)),
      view,
      hint(
        "Set any calorie or macro target to 0 to turn it off. Choose tracking targets appropriate for your needs.",
      ),
    ),
    [btn("Cancel", null, closeModal), save],
    "wide",
  );
}

export function waterEditor(
  ctx,
  entry = null,
  ml = ctx.goals.unit === "oz" ? toMl(8, "oz") : 250,
  back = null,
  warning = "",
) {
  const { unit, quantity, volume } = waterFields(ctx.goals.unit, entry?.ml ?? ml);
  const date = dateField(entry?.day || ctx.day);
  const save = commitButton(entry ? "Save changes" : "Log water", "drop", async () => {
    if (!requireValid(quantity, date) || !validDay(date.value)) return;
    const amount = quantity.value + " " + unitName(unit.value);
    const saved = await ctx.save([{ ...entry, kind: "water", day: date.value, ml: volume() }]);
    if (!(await closeAfterSave(ctx, save, saved[0].day))) return;
    if (!entry) ctx.undo(saved, amount + " of water added");
  });
  modal(
    entry ? "Edit water" : "Add water",
    stack(
      warning ? notice(warning, "drop", "warn") : null,
      field(date.value ? "Date" : "Date · today or earlier", date),
      box("pair", field("Amount", quantity), field("Unit", unit)),
    ),
    [btn(back ? "Back" : "Cancel", null, back || closeModal), save],
  );
  quantity.onkeydown = (e) => {
    if (e.key === "Enter") save.click();
  };
  quantity.select();
}
function foodFields(item) {
  const name = Object.assign(input("Food or meal", item.name), { maxLength: 180, required: true });
  const serving = Object.assign(input("Portion", item.serving), { maxLength: 120 });
  const { view, inputs } = numericMacros(item);
  const source = item.source || "Manual entry";
  let edited = false;
  const notes = hint(
    [source, isLinked(item) ? "Logged from a planned meal" : item.note].filter(Boolean).join(" · "),
  );
  const card = box(
    "card stack food-item",
    box("pair", field("Food", name), field("Portion", serving)),
    view,
    notes,
  );
  card.oninput = () => {
    if (isLinked(item) || source === "Manual entry") return;
    edited = true;
    notes.textContent = "Edited by you · " + source + ". Check the totals when changing the portion.";
  };
  return {
    card,
    totals() {
      // Totals update as someone types. Leave unfinished fields alone.
      if (Object.values(inputs).some((v) => !v.validity.valid)) return;
      return Object.fromEntries(Object.entries(inputs).map(([k, v]) => [k, v.valueAsNumber]));
    },
    values() {
      if (!requireValid(name, serving, Object.values(inputs))) return;
      const result = {
        ...item,
        name: name.value.trim(),
        serving: serving.value.trim(),
        source: edited ? ("Edited · " + source).slice(0, 512) : source,
      };
      for (const [k, v] of Object.entries(inputs)) result[k] = v.valueAsNumber;
      return result;
    },
  };
}
export function reviewFoods(ctx, portions, back, slot = nowSlot()) {
  const items = portions.filter((i) => i.waterMl == null);
  const waterMl = total(
    portions.filter((i) => i.waterMl != null),
    "waterMl",
  );
  if (!items.length) return waterEditor(ctx, null, waterMl, back);
  const water = waterMl ? waterFields(ctx.goals.unit, waterMl) : null;
  const edit = !!items[0]?.id;
  const date = dateField(items[0].day || ctx.day);
  const category = select(slotOptions, items[0].slot || slot);
  const panel = stack(
    box("pair", field(date.value ? "Date" : "Date · today or earlier", date), field("Meal", category)),
  );
  const fields = items.map(foodFields);
  const sums = hint("");
  const mismatch = hint("");
  mismatch.classList.add("warn");
  const update = () => {
    const values = fields.map((f) => f.totals()).filter(Boolean);
    mismatch.textContent = values.some((v) => {
      const energy = (v.protein + v.carbs) * 4 + v.fat * 9;
      return energy > 0 && Math.abs(energy - v.kcal) > Math.max(25, 0.2 * v.kcal);
    })
      ? "Check these totals. The listed macros imply a different calorie count using 4 kcal/g for protein and carbs and 9 kcal/g for fat. Fiber and rounding can affect the comparison."
      : "";
    mismatch.hidden = !mismatch.textContent;
    sums.textContent = Object.keys(nutrients)
      .map((k) => nutrients[k] + " " + prettyAmount(total(values, k), k))
      .join(" · ");
  };
  panel.append(
    ...fields.map((x) => x.card),
    sums,
    mismatch,
    hint(
      "These are totals for the full portion shown. Adjust the numbers if you edit a portion. Verify estimates against labels when possible.",
    ),
  );
  if (water)
    panel.append(
      box(
        "card stack",
        box("pair", field("Water", water.quantity), field("Unit", water.unit)),
        hint("Water is recorded separately in your hydration log."),
      ),
    );
  if (items.some((f) => f.source?.startsWith("AI estimate")))
    panel.prepend(
      notice(
        "A model estimated these values. It may be wrong about the food or preparation. Review every field.",
        "sparkle",
        "warn",
      ),
    );
  const save = commitButton(
    edit ? "Save changes" : water ? "Log food and water" : "Log food",
    "check",
    async () => {
      if (!requireValid(date) || !validDay(date.value)) return;
      const records = fields.map((f) => f.values());
      if (records.some((i) => !i)) return;
      const entries = records.map((v) => ({
        ...v,
        kind: "food",
        day: date.value,
        slot: category.value,
      }));
      if (water) {
        if (!requireValid(water.quantity)) return;
        entries.push({ kind: "water", day: date.value, ml: water.volume() });
      }
      const added = await ctx.save(entries);
      if (!(await closeAfterSave(ctx, save, added[0].day))) return;
      if (!edit)
        ctx.undo(added, "Logged " + total(records, "kcal") + " kcal" + (water ? " and water" : ""));
    },
  );
  save.id = "confirm-food";
  modal(
    edit ? "Edit food" : water ? "Review food and water" : "Review food",
    panel,
    [btn(back ? "Back" : "Cancel", null, back || closeModal), save],
    "wide",
  );
  panel.onchange = update;
  if (items[0].name) update();
}
export function foodAI(ctx, initial, back) {
  const description = Object.assign(input("A turkey sandwich with 2 tsp mayo", initial), {
    maxLength: 1000,
  });
  modelForm(ctx, {
    feature: "nutrition",
    title: "Estimate food with AI",
    body: stack(
      field("Food and portion", description),
      hint(
        "A local or cloud model can interpret unusual foods. This is an estimate from the model, not a live nutrition search. Aether checks recognized portions against the local USDA table.",
      ),
    ),
    prompt: () => {
      if (!description.value.trim()) throw Error("Enter a food and portion first.");
      return [
        "Estimate the nutrition for the specified portions. Return only JSON with an items array, one object per food.",
        'Each item: {"name":"food, including preparation","serving":"quantity and unit only","kcal":0,"protein":0,"carbs":0,"fat":0,"note":"brief assumptions"}.',
        "Give numeric kcal and grams per ENTIRE portion. Keep servings faithful to the input. Do not give advice or invent database IDs.",
        "Food: " + description.value.trim(),
      ].join("\n");
    },
    onCancel: back,
    action: "Estimate",
    review: async (text, source, again, isCurrent) => {
      let items;
      try {
        items = (await ctx.api("nutrition", { text: description.value.trim() })).items;
      } catch {
        // A plate may contain more items than the desktop bridge has slots.
        // Validate one at a time and abandon the review if its owner closed.
        items = [];
        for (const v of listFromModel(text)) {
          if (!isCurrent()) return;
          const serving = plain(v.serving, 120),
            name = plain(v.name);
          try {
            const checked = await ctx.api("nutrition", { text: serving + " " + name });
            if (checked.items.length === 1) {
              items.push(checked.items[0]);
              continue;
            }
          } catch {
            /* The local table only covers its listed foods. */
          }
          if (/^(?:(?:plain|drinking|tap) )?water$/i.test(name))
            throw Error("Enter water in cups, ml or fl oz so it can be added to hydration.");
          items.push({
            ...nutritionFromModel(v),
            serving,
            source: ("AI estimate · " + source).slice(0, 512),
            note: v.note ? plain(v.note, 600) : "Confirm the preparation.",
          });
        }
      }
      if (isCurrent()) reviewFoods(ctx, items, again);
    },
  });
}
function manualFood(ctx, name = "", back) {
  reviewFoods(
    ctx,
    [
      {
        name: name.slice(0, 180),
        serving: "",
        kcal: 0,
        protein: 0,
        carbs: 0,
        fat: 0,
        source: "Manual entry",
        note: "",
      },
    ],
    back,
  );
}
async function scanFood(ctx, name = "", back = closeModal) {
  const { scanLabel } = await import("./label.js");
  scanLabel(ctx, name, back);
}
export function foodEditor(ctx, initial = "", error = "") {
  const text = Object.assign(input("6 oz of chicken breast", initial), {
    maxLength: 1000,
    id: "food-text",
  });
  const matches = box("food-examples");
  const info = hint(error);
  info.classList.add("warn");
  const choose = (sample) => {
    text.value = sample;
    text.focus();
    info.textContent = "";
  };
  const lookup = commitButton("Estimate locally", "search", async () => {
    const query = text.value.trim();
    if (!query) return text.focus();
    const isCurrent = () =>
      lookup.isConnected && lookup.closest("dialog")?.open && text.value.trim() === query;
    try {
      const { items } = await ctx.api("nutrition", { text: query });
      if (isCurrent()) reviewFoods(ctx, items, () => foodEditor(ctx, query));
    } catch (e) {
      if (isCurrent()) info.textContent = e.message + " Try the list, an AI estimate or manual entry.";
    }
  });
  lookup.id = "local-estimate";
  const manual = () => manualFood(ctx, text.value, () => foodEditor(ctx, text.value));
  const browse = make("details", "food-browse", make("summary", "", "Browse offline foods"));
  const search = input("Search examples");
  const results = box("food-search-list");
  browse.append(stack(search, results));
  ctx
    .api("nutrition-samples")
    .then(({ foods }) => {
      if (!matches.isConnected) return;
      for (const sample of foods.slice(0, 4))
        matches.append(btn(sample, null, () => choose(sample), "mini-option"));
      search.oninput = () => {
        const needle = search.value.toLowerCase().trim();
        results.replaceChildren(
          ...foods
            .filter((s) => s.toLowerCase().includes(needle))
            .map((s) =>
              btn(
                s,
                null,
                () => {
                  browse.open = false;
                  choose(s);
                },
                "food-lookup-option",
              ),
            ),
        );
        if (!results.childElementCount) results.append(hint("No match. Try manual entry or AI."));
      };
      search.oninput();
    })
    .catch(() => {
      if (matches.isConnected)
        results.replaceChildren(
          hint("Couldn’t load examples. Enter a measured portion above or use manual entry."),
        );
    });
  text.onkeydown = (e) => {
    if (e.key === "Enter") lookup.click();
  };
  modal(
    "Log food",
    stack(
      field("Food and amount", text),
      matches,
      info,
      browse,
      hint(
        "Offline estimates use USDA data. Separate foods with “and” or “+”. Check the preparation before saving.",
      ),
    ),
    [
      btn("Manual entry", "edit", manual, "subtle"),
      btn(
        "Scan label",
        "scan",
        () => scanFood(ctx, text.value, () => foodEditor(ctx, text.value)),
        "subtle",
      ),
      spacer(),
      btn("Use AI", "sparkle", () => foodAI(ctx, text.value, () => foodEditor(ctx, text.value))),
      lookup,
    ],
    "wide",
  );
  text.focus();
}
function progress(label, n, goal, unit, color) {
  const bar = box("goal-meter", box(""));
  bar.firstChild.style.width = Math.min(100, (100 * n) / goal) + "%";
  bar.firstChild.style.backgroundColor = color;
  return box(
    "goal-group",
    row(
      make("span", "", label),
      hint(n.toLocaleString() + (goal ? " / " + goal.toLocaleString() : "") + " " + unit),
    ),
    goal ? bar : null,
  );
}
export function renderFood(ctx) {
  const { entries, day, goals } = ctx;
  const foods = entries.filter((f) => f.day === day && f.kind === "food");
  const water = entries.filter((f) => f.day === day && f.kind === "water");
  const unit = goals.unit,
    kcal = total(foods, "kcal");
  const open = btn("Log food", "plus", () => foodEditor(ctx), "primary");
  const page = box(
    "page stack",
    section(
      "Nutrition",
      "Daily food, water and nutrient totals.",
      box(
        "row wrap",
        btn("Scan label", "scan", () => scanFood(ctx)),
        btn("Manual entry", "edit", () => manualFood(ctx)),
        open,
      ),
    ),
    box(
      "row wrap",
      dateStepper(ctx),
      box(
        "row wrap",
        btn("Meal plan", "bowl", () => ctx.go("meals", day)),
        btn("Goals", "sliders", () => goalsEditor(ctx)),
      ),
    ),
  );
  const summary = box("card stack fuel-summary");
  const waterPanel = box("card stack");
  const ring = box("fuel-ring", box("", make("strong", "", kcal.toLocaleString()), hint("kcal logged")));
  const color = ["var(--accent)", "var(--mint)", "var(--blue)", "var(--flame)"];
  Object.keys(nutrients).forEach((key, index) => {
    if (index === 0) return;
    const line = box("ring-arc");
    line.style.setProperty("--ring", color[index]);
    line.style.setProperty(
      "--pct",
      goals[key] ? Math.min(100, (100 * total(foods, key)) / goals[key]) + "%" : "0%",
    );
    ring.append(line);
  });
  const bars = box("stack grow", heading("Daily totals"));
  Object.entries(nutrients).forEach(([k, name], idx) =>
    bars.append(progress(name, total(foods, k), goals[k], k === "kcal" ? "kcal" : "g", color[idx])),
  );
  if (!goals.kcal && !goals.protein && !goals.carbs && !goals.fat)
    bars.append(hint("Set goals to show progress rings."));
  summary.append(ring, bars);
  const { logged, goal, ratio } = waterSummary(water, goals);
  const h2o = box(
    "grow stack",
    heading("Water"),
    progress("Logged", logged, goal, unitName(unit), "var(--water)"),
  );
  const shortcuts = box("row wrap");
  for (const value of unit === "ml" ? [200, 350, 500] : [8, 16, 24]) {
    const add = commitButton(
      "+" + value,
      null,
      () => ctx.save([{ day, kind: "water", ml: toMl(value, unit) }]),
      "secondary",
    );
    add.disabled = day > today();
    add.setAttribute("aria-label", "Add " + value + " " + unitName(unit) + " of water");
    shortcuts.append(add);
  }
  h2o.append(
    shortcuts,
    day > today()
      ? hint("Choose today or a past date to log water.")
      : btn("Custom amount", "plus", () => waterEditor(ctx), "subtle"),
  );
  waterPanel.append(row(waterGlass(ratio), h2o));
  const list = box("card stack");
  const remove = async (f) => {
    if (
      await confirmAction(
        "Remove entry?",
        hint(
          "Remove " +
            (f.name || amount(f.ml, unit) + " " + unitName(unit)) +
            " from " +
            pretty(f.day) +
            "?",
        ),
        "Remove",
        "danger",
      )
    )
      await ctx.remove([f.id]);
  };
  list.append(row(heading("Food log"), chip(foods.length + " entries")));
  if (!foods.length)
    list.append(
      hint("Type a serving like “6 oz of chicken breast” to see calories and macros before you log it."),
      btn("Add a food", "utensils", () => foodEditor(ctx)),
    );
  for (const slot of slots) {
    const rows = foods.filter((f) => f.slot === slot);
    if (!rows.length) continue;
    list.append(
      box("row slot-head", heading(capitalize(slot)), hint(prettyAmount(total(rows, "kcal"), "kcal"))),
    );
    for (const f of rows) {
      list.append(
        row(
          box(
            "grow",
            make("strong", "", f.name),
            hint((f.serving ? f.serving + " · " : "") + f.source),
            hint("P " + f.protein + " g · C " + f.carbs + " g · F " + f.fat + " g"),
          ),
          chip(f.kcal + " kcal"),
          tool("Edit " + f.name, "edit", () => reviewFoods(ctx, [f])),
          tool("Remove " + f.name, "trash", () => remove(f)),
        ),
      );
    }
  }
  const waterLog = box("card stack", row(heading("Water log"), chip(water.length + " drinks")));
  if (!water.length) waterLog.append(hint("Use the quick amounts above or enter a different portion."));
  for (const w of water)
    waterLog.append(
      row(
        icon("drop", 17),
        box("grow", amount(w.ml, unit) + " " + unitName(unit)),
        tool("Edit water", "edit", () => waterEditor(ctx, w)),
        tool("Remove water", "trash", () => remove(w)),
      ),
    );
  const graph = box("week-chart");
  const history = Array.from({ length: 7 }, (_, i) => shift(day, i - 6));
  const values = history.map((d) =>
    total(
      entries.filter((e) => e.kind === "food" && e.day === d),
      "kcal",
    ),
  );
  const high = Math.max(1, ...values);
  history.forEach((d, i) => {
    const b = btn("", null, () => ctx.navigate(d), "chart-day");
    const col = box("chart-fill");
    col.style.height = (values[i] / high) * 100 + "%";
    b.title = pretty(d) + " · " + values[i] + " kcal";
    b.append(hint(String(values[i])), box("chart-track", col), hint(pretty(d, { weekday: "short" })));
    graph.append(b);
  });
  page.append(
    box(
      "diet-layout",
      stack(summary, list),
      stack(waterPanel, box("card stack", heading("Calories over 7 days"), graph), waterLog),
    ),
  );
  ctx.root.replaceChildren(page);
}
