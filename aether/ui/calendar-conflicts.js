import { box, btn, heading, hint, input, make, modal, closeModal, stack } from "./kit.js";
import { clock, pretty } from "./dates.js";
import { conflictGroups, nextSlot } from "./daily-plan.js";

const timeLabel = (item) => clock(item.time) + (item.end ? " – " + clock(item.end) : "");
const active = (item) => item.time && !item.done;
const rules =
  "Only open, timed events are checked. A missing end reserves the start minute. Adjacent times are fine.";

function proposedConflicts(drafts, events) {
  const replacing = new Set(drafts.map((entry) => entry.id));
  const others = events.filter((entry) => !replacing.has(entry.id));
  return conflictGroups([...drafts, ...others]).filter((group) =>
    group.events.some((event) => drafts.includes(event)),
  );
}

// Reopening a completed event reserves its previous time again. Both Today
// and Calendar use the same review as an edit if that slot is now occupied.
export async function toggleScheduled(ctx, item) {
  const proposed = { ...item, done: !item.done };
  if (item.kind === "event" && active(proposed)) {
    const { events } = await ctx.api("planner-busy", { days: [item.day] });
    if (!ctx.canOpen()) return;
    const conflicts = proposedConflicts([proposed], events);
    if (conflicts.length) {
      const { editEvent } = await import("./calendar.js");
      if (ctx.canOpen()) editEvent(ctx, proposed, { conflicts });
      return;
    }
  }
  return ctx.save([proposed]);
}

// Keep a conflicting form intact so the user can edit any field. Acknowledgment
// belongs to the current draft and the conflicts that were actually displayed.
export function checkSchedule(ctx, panel, reopening) {
  const review = box("busy-review stack");
  review.hidden = true;
  review.setAttribute("aria-live", "polite");
  panel.append(review);
  let ticket = 0;
  let reviewed;
  let accept;
  function reset(event) {
    if (event.target === accept) return;
    ticket++;
    reviewed = null;
    review.replaceChildren();
    review.hidden = true;
  }
  panel.addEventListener("input", reset);
  panel.addEventListener("change", reset);
  function show(entries, groups) {
    const stamp = JSON.stringify(
      groups.map((group) =>
        group.events.map(({ id, day, time, end, name }) => [id, day, time, end, name]),
      ),
    );
    if (reviewed === stamp && accept.checked) return true;
    reviewed = stamp;
    const contents = box("busy-times");
    for (const group of groups) {
      contents.append(heading(pretty(group.day, { month: "short", day: "numeric", year: "numeric" })));
      for (const event of group.events) {
        const label = entries.includes(event) ? "Draft" : "Calendar";
        contents.append(make("div", "busy-time", timeLabel(event) + " · " + label + " · " + event.name));
      }
    }
    accept = input("", "", "checkbox");
    accept.id = "keep-overlaps";
    review.replaceChildren(
      heading("These events overlap"),
      contents,
      hint(rules),
      make("label", "row", accept, "Keep these overlaps when saving"),
      hint("Change a time above, or check the box and save again."),
    );
    review.hidden = false;
    accept.focus({ preventScroll: true });
    review.scrollIntoView({ block: "nearest" });
    return false;
  }
  if (reopening) show([reopening.item], reopening.conflicts);
  return async (entries) => {
    const drafts = entries.filter(active);
    if (!drafts.length) return true;
    const version = ++ticket;
    const days = [...new Set(drafts.map((item) => item.day))];
    const { events } = await ctx.api("planner-busy", { days });
    if (version !== ticket || !review.closest("dialog[open]")) return false;
    const groups = proposedConflicts(drafts, events);
    return !groups.length || show(drafts, groups);
  };
}

export function conflictButton(ctx, events, edit) {
  const groups = conflictGroups(events);
  if (!groups.length) return null;
  const count = groups.reduce((n, group) => n + group.events.length, 0);
  function review() {
    const body = stack(
      heading(pretty(ctx.day)),
      hint(rules),
      hint("Move one event at a time. A suggested slot opens an editable draft on this date."),
    );
    for (const group of groups) {
      const card = box("busy-times");
      for (const event of group.events) {
        const slot = nextSlot(event, events);
        const move = slot
          ? btn("Try " + timeLabel(slot), "clock", () => edit({ ...event, ...slot }, timeLabel(event)))
          : hint("No later slot");
        if (slot) move.setAttribute("aria-label", "Move " + event.name + " to " + timeLabel(slot));
        card.append(
          box(
            "busy-event",
            box("grow", make("strong", "", event.name), hint(timeLabel(event))),
            box(
              "row wrap",
              btn("Edit", "edit", () => edit(event), "subtle"),
              move,
            ),
          ),
        );
      }
      body.append(card);
    }
    modal("Review overlaps", body, [btn("Close", null, closeModal)], "wide");
  }
  return btn("Review overlaps · " + count + " events", "clock", review, "busy-launch");
}
