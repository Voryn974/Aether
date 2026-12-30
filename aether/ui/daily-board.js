import {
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
  row,
  spacer,
  stack,
  toast,
  tool,
  cutOffNotice,
} from "./kit.js";
import { icon } from "./icons.js";
import { capitalize, clock, pretty, slots, today, waterSummary } from "./dates.js";
import { briefingPrompt, conflictGroups } from "./daily-plan.js";

const choices = {
  schedule: ["Schedule", "calendar"],
  water: ["Water", "drop"],
  nutrition: ["Nutrition", "utensils"],
  habits: ["Habits", "habit"],
  focus: ["Focus", "focus"],
  meals: ["Meal plan", "bowl"],
  training: ["Workouts", "barbell"],
  recovery: ["Recovery", "heart"],
};
const standard = ["schedule", "water", "nutrition", "habits", "focus"];
const setting = (ctx) => ctx.entries.find((record) => record.kind === "dashboard");
const widgets = (ctx) => setting(ctx)?.widgets || standard;
const onDay = (ctx, kind) => ctx.entries.filter((e) => e.day === ctx.day && e.kind === kind);
const minutes = (items) => items.reduce((sum, item) => sum + item.minutes, 0);
const completed = (items) => items.filter((e) => e.done);
const duration = (n) => Math.floor(n / 60) + "h " + String(n % 60).padStart(2, "0") + "m";
const dateLabel = (day) =>
  pretty(day, { weekday: "long", month: "long", day: "numeric", year: "numeric" });

export function customize(ctx) {
  let active = widgets(ctx).slice();
  const list = box("board-options");
  const status = hint();
  status.setAttribute("role", "status");
  function draw(message, focus) {
    list.replaceChildren();
    const all = [...active, ...Object.keys(choices).filter((key) => !active.includes(key))];
    for (const [index, key] of all.entries()) {
      const [title, glyph] = choices[key];
      const show = input("", "", "checkbox");
      show.checked = active.includes(key);
      show.setAttribute("aria-label", "Show " + title);
      show.onchange = () => {
        active = show.checked ? [...active, key] : active.filter((id) => id !== key);
        draw(title + (show.checked ? " shown" : " hidden"), () =>
          list.querySelector('[data-card="' + key + '"] input'),
        );
      };
      const move = (step) => {
        const direction = step === 1 ? "down" : "up";
        const destination = index + step;
        const button = tool("Move " + title + " " + direction, "down", () => {
          [active[index], active[destination]] = [active[destination], active[index]];
          draw(title + " moved to position " + (destination + 1), () => {
            const moved = list.children[destination];
            const again = moved.querySelector("." + direction);
            return again.disabled ? moved.querySelector("button:enabled") : again;
          });
        });
        button.classList.add(direction);
        button.disabled = !show.checked || destination < 0 || destination >= active.length;
        return button;
      };
      const card = box(
        "board-choice",
        make("label", "row grow", show, icon(glyph, 16), title),
        move(-1),
        move(1),
      );
      card.dataset.card = key;
      list.append(card);
    }
    status.textContent = [message, active.length ? active.length + " shown" : "Show at least one widget"]
      .filter(Boolean)
      .join(" · ");
    save.disabled = active.length === 0;
    focus?.()?.focus();
  }
  const save = commitButton("Save layout", "check", async () => {
    if (!active.length) return toast("Show at least one widget.");
    const controls = [reset, ...list.querySelectorAll("input,button:enabled")];
    controls.forEach((node) => (node.disabled = true));
    try {
      // Layout changes should preserve Quick entry text and its last Undo action.
      await ctx.api("planner-save", {
        entries: [{ ...setting(ctx), kind: "dashboard", widgets: active }],
      });
    } finally {
      controls.forEach((node) => (node.disabled = false));
    }
    if (!save.closest("dialog[open]")) return;
    closeModal();
    await ctx.load();
    ctx.root.querySelector("#day-customize")?.focus({ preventScroll: true });
  });
  const reset = btn(
    "Restore defaults",
    "undo",
    () => {
      active = standard.slice();
      draw("Default layout restored");
    },
    "subtle",
  );
  draw();
  modal(
    "Customize Today",
    stack(
      hint("Show widgets or move them up and down. The layout applies to every day in this planner."),
      list,
      status,
    ),
    [reset, spacer(), btn("Cancel", null, closeModal), save],
  );
}

async function goRecovery(ctx, modalElement) {
  const { showRecovery } = await import("./insights.js");
  if (!ctx.isCurrent() || (modalElement ? !modalElement.closest("dialog[open]") : !ctx.canOpen()))
    return;
  if (modalElement) closeModal();
  showRecovery();
  await ctx.go("insights", ctx.day);
}

function optionalWidget(ctx, key) {
  const open = () =>
    key === "recovery" ? goRecovery(ctx) : ctx.go(key === "meals" ? "meals" : "workouts", ctx.day);
  const [name, glyph] = choices[key];
  const widget = box("day-block board-extra", row(btn(name, "right", open, "block-title"), icon(glyph)));
  if (key === "meals") {
    const items = onDay(ctx, "meal").sort((a, b) => slots.indexOf(a.slot) - slots.indexOf(b.slot));
    if (!items.length) widget.append(hint("No meals planned."));
    for (const meal of items.slice(0, 3)) {
      const line = make("div", "truncate", hint(capitalize(meal.slot)), meal.name);
      line.title = meal.name;
      widget.append(line);
    }
    widget.append(
      btn(items.length > 3 ? "View all " + items.length : "Open meal plan", null, open, "inline-more"),
    );
  } else if (key === "training") {
    const all = onDay(ctx, "workout");
    const next = all.find((entry) => !entry.done);
    const title = next?.name || (all.length ? "All complete" : "No workout planned");
    const detail = make("div", "truncate", title);
    detail.title = title;
    widget.append(
      box("big-stat", String(minutes(completed(all))), make("small", "", "min")),
      hint(completed(all).length + " of " + all.length + " completed"),
      detail,
      btn("Open workouts", null, open, "inline-more"),
    );
  } else {
    const [log] = onDay(ctx, "recovery");
    const text = log?.sleep ? duration(log.sleep) : "—";
    widget.append(
      box("big-stat", text),
      hint(log?.sleep ? "Sleep recorded" : "No sleep recorded"),
      hint(log?.energy ? "Energy " + log.energy + "/5" : log ? "Checked in" : "No check-in on this day"),
      btn(ctx.day > today() ? "Review trends" : "Open check-in", null, open, "inline-more"),
    );
  }
  return widget;
}

export function dashboard(ctx, standardWidgets) {
  const arrangement = widgets(ctx);
  const grid = box("day-grid");
  grid.classList.toggle("custom-grid", arrangement.join() !== standard.join());
  for (const key of arrangement) {
    const node = standardWidgets[key]?.(ctx) || optionalWidget(ctx, key);
    node.dataset.widget = key;
    grid.append(node);
  }
  return grid;
}

// The optional prompt receives only open calendar events. Keep other cards and
// notes out of the model request, even when the user opts into event titles.
async function askForBriefing(ctx, events, origin) {
  const { modelForm } = await import("./planner-ai.js");
  if (!origin.closest("dialog[open]") || !ctx.isCurrent()) return;
  const titles = input("", "", "checkbox");
  titles.id = "brief-titles";
  const extra = editArea("", "Optional priorities or constraints", 1000, 2);
  const body = stack(
    hint(
      "Share only open event times and the date. Notes, workouts, check-ins and other logs stay local.",
    ),
    events.length > 40 ? hint("Limited to the first 40 open events.") : null,
    make("label", "row", titles, "Include event titles"),
    field("Instructions for this briefing", extra),
  );
  modelForm(ctx, {
    title: "Brief my schedule",
    body,
    feature: "planner",
    structured: false,
    action: "Generate briefing",
    onCancel: () => briefing(ctx),
    prompt: () =>
      [briefingPrompt(ctx.day, events, titles.checked), extra.value.trim()].filter(Boolean).join("\n"),
    review(text, provider, back, _isCurrent, truncated) {
      const output = box("brief-output", text);
      modal(
        "Schedule suggestions",
        stack(
          hint(
            "AI-generated by " + provider + ". Verify times and priorities. Your calendar is unchanged.",
          ),
          output,
          truncated ? cutOffNotice() : null,
        ),
        [btn("Back", "back", back), btn("Done", "check", closeModal, "primary")],
        "wide",
      );
    },
  });
}

export function briefing(ctx) {
  const events = onDay(ctx, "event");
  const open = events
    .filter((item) => !item.done)
    .sort((a, b) => (a.time || "24:00").localeCompare(b.time || "24:00"));
  const clashes = conflictGroups(open);
  const training = onDay(ctx, "workout");
  const habits = ctx.entries.filter((e) => e.kind === "habit" && e.start <= ctx.day);
  const focus = minutes(onDay(ctx, "focus"));
  const { logged, goal } = waterSummary(onDay(ctx, "water"), ctx.goals);
  const water = logged + " / " + goal + (ctx.goals.unit === "oz" ? " fl oz" : " ml");
  const [recovery] = onDay(ctx, "recovery");
  const content = stack(
    heading(dateLabel(ctx.day)),
    hint("This overview uses your local planner. No AI or network is needed."),
  );
  function jump(page) {
    if (page === "insights") return goRecovery(ctx, content);
    closeModal();
    return ctx.go(page, ctx.day);
  }
  const calendar = box(
    "brief-agenda",
    row(
      heading(
        open.length
          ? open.length + (open.length === 1 ? " open event" : " open events")
          : "No open events",
      ),
      btn("Open calendar", "calendar", () => jump("calendar"), "subtle"),
    ),
  );
  if (clashes.length)
    calendar.append(
      btn("Overlapping events · Review in Calendar", "clock", () => jump("calendar"), "busy-launch"),
    );
  for (const entry of open.slice(0, 8))
    calendar.append(
      box(
        "brief-line",
        hint(entry.time ? clock(entry.time) + (entry.end ? " – " + clock(entry.end) : "") : "Any time"),
        make("strong", "", entry.name),
      ),
    );
  if (open.length > 8) calendar.append(hint("And " + (open.length - 8) + " more in Calendar"));
  const links = box("brief-links");
  for (const [page, label, summary] of [
    [
      "workouts",
      "Workouts",
      training.length
        ? completed(training).length + " of " + training.length + " complete"
        : "None planned",
    ],
    ["insights", "Sleep", recovery?.sleep ? duration(recovery.sleep) : "No reading"],
    ["meals", "Meal plan", onDay(ctx, "meal").length + " planned"],
    ["food", "Water", water],
    [
      "habits",
      "Habits",
      habits.length ? onDay(ctx, "check").length + " of " + habits.length + " checked" : "No habits",
    ],
    ["focus", "Focus", focus + " min"],
  ]) {
    const link = btn("", null, () => jump(page), "brief-link");
    link.append(box("grow", hint(label), make("strong", "", summary)), icon("right", 15));
    links.append(link);
  }
  content.append(calendar, links);
  const ai = btn("Brief with AI", "sparkle", () => askForBriefing(ctx, open, content));
  ai.disabled = !open.length;
  if (ai.disabled) content.append(hint("Add an open calendar event to try an AI schedule briefing."));
  modal("Daily briefing", content, [ai, btn("Done", "check", closeModal, "primary")], "wide");
}
