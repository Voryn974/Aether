"""Data-only operations for the optional planner. No network tools here."""

from .validation import field


def handle(planner, action, p):
    if action == "planner":
        result = planner.read(
            field(p, "start", 10),
            field(p, "end", 10),
            field(p, "anchor", 10),
            meal_links=p.get("mealLinks", False),
        )
        events = [item["id"] for item in result["entries"] if item["kind"] == "event"]
        try:
            result["reminders"] = planner.reminders.leads(events)
        except ValueError:
            # The calendar still opens. The reminder list reports this problem.
            result["reminders"] = {}
        return result
    if action == "planner-reminders":
        if p:
            raise ValueError("Unexpected reminder options.")
        return planner.reminders.scan()
    if action == "planner-reminder-answer":
        if set(p) != {"items", "snooze"}:
            raise ValueError("Choose a reminder to dismiss.")
        return planner.reminders.answer(p["items"], p["snooze"])
    if action == "planner-reminder-titles":
        if set(p) != {"show"}:
            raise ValueError("Choose whether notifications show event titles.")
        return planner.reminders.titles(p["show"])
    if action == "planner-busy":
        if set(p) != {"days"}:
            raise ValueError("Choose calendar dates to check for overlapping events.")
        return {"events": planner.busy(p["days"])}
    if action == "planner-search":
        if set(p) != {"query"}:
            raise ValueError("Provide a calendar search term.")
        return {"matches": planner.search(field(p, "query", 128))}
    if action == "planner-save":
        return planner.reminders.save(p.get("entries"), p.get("remind"), previous=p.get("previous"))
    if action == "planner-delete":
        deleted = planner.delete(p.get("ids"), previous=p.get("previous"))
        planner.reminders.touch()
        return {"deleted": deleted}
    if action == "planner-meal-week":
        if set(p) != {"entries", "undo", "confirm", "preferences"} or p["confirm"] is not True:
            raise ValueError("Review and confirm the meal plan first.")
        return {
            "entries": planner.meal_week(p["entries"], undo=p["undo"], preferences=p["preferences"])
        }
    if action == "planner-goals":
        return planner.goals(p)
    if action == "planner-health-preview":
        return planner.preview_health(p)
    if action == "planner-health-import":
        return planner.import_health(p)
    if action == "planner-health-discard":
        if set(p) != {"review"}:
            raise ValueError("Choose one transfer preview.")
        planner.discard_health(field(p, "review", 32))
        return {}
    if action == "planner-clear":
        if p.get("confirm") is not True:
            raise ValueError("Confirm clearing your planner.")
        deleted = planner.clear()
        planner.reminders.clear()
        return {"deleted": deleted}
    if action == "nutrition":
        from .nutrition import estimate

        return {"items": estimate(field(p, "text", 1000))}
    if action == "nutrition-samples":
        from .nutrition import foods

        return {"foods": foods()}
    raise ValueError("Unknown planner action.")
