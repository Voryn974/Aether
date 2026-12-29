// A batch belongs to the user's local planner. Shopping and meals only forecast
// coverage. A reviewed action here is the only way this screen changes stock.
import {
  box,
  btn,
  chip,
  closeModal,
  commitButton,
  confirmAction,
  field,
  heading,
  hint,
  input,
  make,
  modal,
  numberField,
  para,
  requireValid,
  row,
  select,
  spacer,
  stack,
  toast,
  tool,
} from "./kit.js";
import { pretty, today } from "./dates.js";
import { expiry, pantryUnits, quantity } from "./pantry-data.js";
import { icon } from "./icons.js";

const fullDate = (date) => pretty(date, { month: "short", day: "numeric", year: "numeric" });
const batchLabel = (lot) => quantity(lot.amount, lot.unit) + " " + lot.name;

export function stockEditor(ctx, lot = {}) {
  const editing = !!lot.id;
  const name = Object.assign(input("For example, rolled oats", lot.name), {
    name: "stockName",
    maxLength: 180,
    required: true,
  });
  const amount = Object.assign(numberField(lot.amount ?? 1, 0.001, 1e6, "any"), {
    name: "stockAmount",
  });
  const unit = select(pantryUnits, lot.unit);
  unit.name = "stockUnit";
  const expires = Object.assign(input("", lot.expires, "date"), {
    name: "stockExpiry",
    min: "0100-01-01",
    max: "9998-12-31",
  });
  const message = hint();
  const update = () => {
    const when = expiry(expires.value);
    message.classList.toggle("warn", !!when);
    message.textContent =
      when === "Expired"
        ? "This date has passed. The batch won’t count toward groceries."
        : "Coverage stops after this date. Omit it for undated stock.";
  };
  expires.oninput = update;
  update();
  const form = make(
    "form",
    "stack",
    field("Ingredient", name),
    hint("Match the wording in your recipe, including preparation. Keep the quantity separate."),
    box("pair", field("Quantity", amount), field("Unit", unit)),
    field("Expiration date · optional", expires),
    message,
    hint(
      "Add separate batches for items with different dates. Check storage and package guidance before use.",
    ),
  );
  const save = commitButton(editing ? "Save stock" : "Add to pantry", "check", async () => {
    name.value = name.value.trim();
    if (!form.reportValidity()) return;
    const entry = {
      kind: "pantry",
      name: name.value,
      amount: amount.valueAsNumber,
      unit: unit.value,
      expires: expires.value,
    };
    if (editing) entry.id = lot.id;
    await ctx.save([entry], editing ? lot : undefined);
    if (!save.isConnected) return;
    closeModal();
    toast("Pantry updated.");
  });
  form.onsubmit = (e) => {
    e.preventDefault();
    save.click();
  };
  modal(
    editing ? "Edit stock" : "Add stock",
    form,
    [btn("Cancel", null, closeModal), save],
    "meal-dialog",
  );
  name.focus();
}

function useStock(ctx, lot) {
  const used = Object.assign(numberField(Math.min(1, lot.amount), 0.001, lot.amount, "any"), {
    name: "stockUsed",
  });
  const report = para();
  const remaining = () => Number((lot.amount - used.valueAsNumber).toPrecision(12));
  const update = () => {
    const left = remaining();
    report.textContent = !used.validity.valid
      ? "Check the quantity."
      : !left
        ? "This will remove the empty batch."
        : left < 0.001
          ? "Leave at least 0.001 or use the entire batch."
          : quantity(left, lot.unit) + " remaining.";
  };
  used.oninput = update;
  update();
  const save = commitButton("Update stock", "check", async () => {
    if (!requireValid(used)) return;
    const amount = remaining();
    if (!amount) await ctx.remove([lot.id], lot);
    else await ctx.save([{ ...lot, amount }], lot);
    if (save.isConnected) closeModal();
  });
  const all = btn(
    "All",
    null,
    () => {
      used.value = lot.amount;
      update();
    },
    "subtle",
  );
  modal(
    "Record stock used",
    stack(
      heading(batchLabel(lot)),
      row(box("grow", field("Amount used · " + lot.unit, used)), all),
      report,
      hint("This changes just this batch. Meal plans and nutrition logs stay as they are."),
    ),
    [btn("Cancel", null, closeModal), save],
    "meal-dialog",
  );
}

function stockRow(ctx, lot) {
  const status = expiry(lot.expires);
  const remove = commitButton(
    "",
    "trash",
    async () => {
      if (
        await confirmAction(
          "Remove this batch?",
          stack(
            heading(batchLabel(lot)),
            para(lot.expires ? "Dated " + fullDate(lot.expires) : "Undated stock"),
            hint("Grocery coverage will update. Recipes and meal plans stay in place."),
          ),
          "Remove batch",
          "danger",
        )
      ) {
        await ctx.remove([lot.id], lot);
      }
    },
    "icon",
  );
  remove.setAttribute("aria-label", "Remove " + lot.name);
  const use = btn("Use", "minus", () => useStock(ctx, lot), "subtle");
  use.setAttribute("aria-label", "Record use of " + lot.name);
  return box(
    "pantry-item",
    box("meal-glyph meal-lunch", icon("cube", 18)),
    box(
      "grow",
      make("strong", "", lot.name),
      hint(lot.expires ? (status || "Expires") + " · " + fullDate(lot.expires) : "No date recorded"),
    ),
    chip(quantity(lot.amount, lot.unit) + (lot.unit === "each" ? " each" : "")),
    box(
      "row pantry-row-actions",
      use,
      tool("Edit " + lot.name, "edit", () => stockEditor(ctx, lot)),
      remove,
    ),
  );
}

export function pantryStatus(ctx) {
  const now = today();
  const old = ctx.pantry.filter((lot) => lot.expires && lot.expires < now).length;
  const soon = ctx.pantry.filter((lot) => lot.expires >= now && expiry(lot.expires, now)).length;
  return { old, soon };
}

export function pantryPage(ctx) {
  const lots = ctx.pantry
    .slice()
    .sort(
      (a, b) =>
        (a.expires || "9999").localeCompare(b.expires || "9999") || a.name.localeCompare(b.name),
    );
  const count = lots.length;
  const { old, soon } = pantryStatus(ctx);
  const add = btn("Add stock", "plus", () => stockEditor(ctx), "primary");
  const card = box("card stack", box("row wrap", heading("On hand"), spacer(), add));
  const info = hint(
    "Dated batches are used first for grocery estimates. Expired stock is excluded. Update amounts here as you use them.",
  );
  if (!count) {
    card.append(
      box(
        "pantry-empty",
        icon("cube", 28),
        heading("Start with one ingredient"),
        para(
          "Enter how much you have or use the plus beside a grocery item. Match the ingredient’s name to see how much is covered.",
        ),
      ),
      info,
      btn("Grocery list", "basket", () => ctx.show("groceries"), "subtle"),
    );
    return card;
  }
  const search = input("Find an ingredient", "", "search");
  search.setAttribute("aria-label", "Find pantry stock");
  const filter = select([
    ["all", "All batches · " + count],
    ["soon", "Next 7 days · " + soon],
    ["expired", "Expired · " + old],
  ]);
  filter.setAttribute("aria-label", "Filter stock by expiration");
  const list = box("pantry-list");
  const draw = () => {
    const matches = lots.filter((lot) => {
      const date = expiry(lot.expires);
      if (filter.value === "soon" && (!date || date === "Expired")) return false;
      if (filter.value === "expired" && date !== "Expired") return false;
      return lot.name.toLowerCase().includes(search.value.trim().toLowerCase());
    });
    list.replaceChildren(
      ...matches.map((lot) => {
        const el = stockRow(ctx, lot);
        if (expiry(lot.expires)) el.querySelector(".hint").classList.add("warn");
        return el;
      }),
    );
    if (!matches.length) list.append(hint("No batches match these filters."));
  };
  search.oninput = draw;
  filter.onchange = draw;
  draw();
  card.append(
    info,
    box("pantry-filter", search, filter),
    list,
    row(btn("Check grocery list", "basket", () => ctx.show("groceries"), "subtle")),
  );
  return card;
}
