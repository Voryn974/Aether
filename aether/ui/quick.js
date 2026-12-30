import { closeAfterSave } from "./planner.js";
import {
  box,
  stack,
  hint,
  field,
  select,
  btn,
  modal,
  closeModal,
  commitButton,
  editArea,
  toast,
} from "./kit.js";
import { validDay, shift, pretty } from "./dates.js";
import { eventInputs, repeatInputs, timeValid } from "./calendar.js";
import { checkSchedule } from "./calendar-conflicts.js";
import { foodEditor, reviewFoods, waterEditor, foodAI } from "./food.js";
import { listFromModel, modelForm, plain } from "./planner-ai.js";
import { parseEvents, relativeDate, wantsReminder } from "./schedule-parser.js";

export function reviewEvents(ctx, items, back) {
  const forms = items.map((item) => {
    const form = eventInputs(item);
    if (!item.repeat) return { ...form, records: () => [form.record()] };
    const repeat = repeatInputs(item.repeat);
    form.panel.append(...repeat.nodes);
    return { ...form, records: () => repeat.expand(form.record()) };
  });
  const panel = stack(
    hint("Check dates and times. Save only what you want in your local calendar."),
    ...forms.map(({ panel: eventPanel }) => (items.length > 1 ? box("card", eventPanel) : eventPanel)),
  );
  const approved = checkSchedule(ctx, panel);
  const add = commitButton("Add to calendar", "calendar", async () => {
    const groups = forms.map((f) => f.records());
    if (groups.includes(null)) return;
    const values = groups.flat();
    if (values.length > 64) return toast("Add up to 64 entries at a time. Lower the occurrences.");
    const leads = forms.flatMap((form, i) => form.leads(groups[i]));
    if (!(await approved(values))) return;
    const records = await ctx.save(values, undefined, leads);
    if (!(await closeAfterSave(ctx, add, ctx.active() === "calendar" ? values[0].day : ctx.day))) return;
    ctx.undo(
      records,
      "Added " +
        records.length +
        " " +
        (records.length === 1 ? "event" : "events") +
        " · " +
        pretty(records[0].day),
    );
  });
  modal(
    items.length === 1 ? "Review event" : "Review " + items.length + " events",
    panel,
    [btn(back ? "Back" : "Cancel", null, back || closeModal), add],
    "wide",
  );
}
export function quickAI(ctx, value = "", purpose = "events") {
  const prompt = editArea(value, "Call the dentist tomorrow at 10, then meet the team at noon.", 1000);
  const type = select(
    [
      ["events", "Calendar events"],
      ["food", "Food and calories"],
      ["water", "Water intake"],
    ],
    purpose,
  );
  const again = () => quickAI(ctx, prompt.value, type.value);
  type.onchange = () => {
    if (type.value === "food") foodAI(ctx, prompt.value, () => quickAI(ctx, prompt.value));
    else
      prompt.placeholder =
        type.value === "water" ? "I drank two 12 fl oz glasses of water" : "Lunch on Tuesday at 12:30";
  };
  modelForm(ctx, {
    feature: () => (type.value === "water" ? "nutrition" : "planner"),
    title: "Plan with AI",
    body: stack(
      field("Create", type),
      field("Describe your day", prompt),
      hint("Review the full prompt below, including any active custom instructions."),
    ),
    prompt: () => {
      const text = prompt.value.trim();
      if (!text) throw Error("Describe what you’d like to add.");
      if (type.value === "water")
        return (
          'Convert only the water explicitly described to total milliliters. Reply as JSON {"ml":500} with a positive integer, no extra text. ' +
          text
        );
      return [
        "Turn this request into calendar entries. Today is " +
          ctx.day +
          " (" +
          pretty(ctx.day) +
          "). Use the requested dates and times. Do not invent details.",
        'Return only JSON. Put the event objects with fields name, day, time, end into an items array. Use a descriptive name from the user request, preserving the action and subject. Example for "Take a walk at 9am on 2030-02-09": {"items":[{"name":"Take a walk","day":"2030-02-09","time":"09:00","end":""}]}.',
        "Use 24 hour local time or empty strings when times are unspecified. No Markdown.",
        "Tomorrow means " + shift(ctx.day, 1) + ".",
        "Request: " + text,
      ].join("\n");
    },
    review: (text, _, back) => {
      if (type.value === "water") {
        const [{ ml }] = listFromModel(text, 1);
        if (!Number.isInteger(ml) || ml < 1 || ml > 10000)
          throw Error("Check the quantity and try again.");
        return waterEditor(ctx, null, ml, back);
      }
      const records = listFromModel(text, 10).map((v) => {
        const time = v.time ?? "",
          end = v.end ?? "";
        if (!validDay(v.day) || !timeValid(time) || !timeValid(end))
          throw Error("Couldn’t read that date or time. Please try again.");
        return { kind: "event", day: v.day, name: plain(v.name), time, end, note: "", done: false };
      });
      // The model only drafts events. A request to be reminded stays a local choice.
      if (wantsReminder(prompt.value)) for (const record of records) record.remind = 0;
      const anchored = relativeDate(prompt.value, ctx.day);
      if (records.length === 1 && anchored) records[0].day = anchored;
      reviewEvents(ctx, records, back || again);
    },
  });
}

// Give measured intake a single, deterministic parser, including fractions,
// mixed food-and-water entries, and drinks described in words.
const portionStart =
  /^(?:\d|\.\d|[¼½¾⅓⅔⅛⅜⅝⅞]|(?:an?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|half|quarter)\b)/i;
const intakeStart =
  /^(?:(?:i\s+)?(?:just\s+)?(?:ate|had|drank)\b|i(?:['’]ve| have)\s+(?:just\s+)?(?:eaten|had)\b|(?:food|meal)\s*:|(?:for\s+)?(?:breakfast|lunch|dinner|snack)[:,])/i;
const foodTerms =
  /\b(?:oz|ounces?|lbs?|k?g|grams?|eggs?|cups?|tsp|tbsp|rice|chicken|apples?|bananas?)\b/i;

export async function quickAdd(ctx, value, isCurrent) {
  const text = value.trim();
  const portion = text.replace(/^(?:please\s+)?(?:add|log|track)[:\s]+/i, "");
  const hasWater = /\bwater\b/i.test(portion);
  const waterFirst =
    /^water$/i.test(portion) ||
    (/^water[:\s]+/i.test(portion) && portionStart.test(portion.replace(/^water[:\s]+/i, "")));
  const explicit = intakeStart.test(text);
  if (explicit || waterFirst || portionStart.test(portion)) {
    const query = text.replace(/^(?:food|meal)\s*:\s*/i, "");
    let result;
    try {
      result = await ctx.api("nutrition", { text: query });
    } catch (e) {
      if (!isCurrent()) return;
      const mixed = /\band\b|\bplus\b|[+,;&]/i.test(portion);
      if (hasWater && !mixed && (waterFirst || /\bwater[.!]?$/i.test(portion))) {
        return waterEditor(
          ctx,
          null,
          null,
          null,
          "Enter the amount you drank in ml or US fl oz. The portion could not be measured.",
        );
      }
      if (explicit || hasWater || foodTerms.test(text)) return foodEditor(ctx, query, e.message);
    }
    if (!isCurrent()) return;
    if (result) return reviewFoods(ctx, result.items, () => foodEditor(ctx, query));
  }
  const items = parseEvents(text, ctx.day);
  if (items.length > 10 || items.some((i) => i.name.length > 180)) return quickAI(ctx, text);
  reviewEvents(ctx, items);
}
