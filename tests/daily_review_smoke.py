"""Exercise local Daily planning, opt-in schedule AI and measurements with synthetic records."""

import json
import sys
from datetime import date, timedelta
from pathlib import Path
from threading import Event
from unittest.mock import patch

from aether import generation
from tests.desktop_case import desktop_case


def day(offset=0):
    return (date.today() + timedelta(days=offset)).isoformat()


def seed(ui):
    event = dict(
        kind="event",
        day=day(),
        name="Review <em>notes</em>",
        time="09:00",
        end="10:00",
        done=False,
        note="Private event note",
    )
    exercise = dict(
        kind="workout",
        name="Front squat",
        type="strength",
        minutes=30,
        sets=3,
        reps=8,
        weightUnit="kg",
        muscle="quads",
        distance=0,
        distanceUnit="km",
        note="Training note",
        done=True,
    )
    ui.app.planner.save(
        [
            event,
            {**event, "name": "Team standup", "time": "09:30", "end": "10:30"},
            {**event, "name": "Later event", "time": "13:00", "end": "14:00", "day": day(49)},
            {**exercise, "day": day(), "weight": 40},
            {**exercise, "day": day(-2), "weight": 35},
            {**exercise, "day": day(-30), "weight": 88, "weightUnit": "lb"},
            *[
                dict(
                    kind="recovery",
                    day=day(-n),
                    sleep=480 if n < 14 else 420,
                    hr=68,
                    hrv=39,
                    energy=4,
                    stress=2,
                    note="Morning check-in",
                )
                for n in (0, 1, 3, 8, 15, 17, 22, 46)
            ],
        ]
    )
    ui.app.dispatch("privacy", {"cloud": True})
    ui.app.dispatch("key", {"provider": "openai", "key": "synthetic"})
    ui.click("#privacy")
    ui.wait("document.querySelector('#privacyPage .keyrow')")
    ui.click("#sidebar [data-screen=today]")
    ui.wait("document.querySelector('.schedule-block')?.textContent.includes('Review')")


def fill(ui, selector, value):
    ui.wait(f"document.querySelector({json.dumps(selector)})")
    ui.write(selector, str(value))
    ui.js(
        "document.querySelector("
        + json.dumps(selector)
        + ").dispatchEvent(new Event('change', {bubbles:true}))"
    )


def includes(ui, selector, text):
    ui.wait(
        f"document.querySelector({json.dumps(selector)})?.textContent.includes({json.dumps(text)})"
    )


def closed(ui):
    # Conflict review may re-read a week, save and load the calendar before
    # the editor can close. Wait for completion even on a busy test host.
    ui.wait("!document.querySelector('#dialog').open", 12)


def save(ui):
    ui.click("#dialog[open] #dialogactions .primary")
    closed(ui)


def records(ui, kind):
    return [r for r in ui.app.planner.snapshot()["entries"] if r["kind"] == kind]


def dashboard(ui):
    ui.write("#day-entry", "Keep my draft")
    ui.click("#day-customize")
    ui.click("[data-card=water] .up")
    assert ui.js("document.activeElement.closest('[data-card]')?.dataset.card") == "water"
    ui.click("[data-card=habits] input")
    ui.click("[data-card=training] input")
    ui.click("[data-card=recovery] input")
    ui.click("[data-card=meals] input")
    ui.check_size()
    ui.capture("daily-layout")
    save(ui)
    order = "water,schedule,nutrition,focus,training,recovery,meals"
    ui.wait(
        "[...document.querySelectorAll('.day-grid > *')].map(x=>x.dataset.widget).join(',')==="
        + json.dumps(order)
    )
    assert ui.js("document.querySelector('#day-entry').value") == "Keep my draft"
    ui.check_size()
    ui.capture("daily-today")
    ui.click("#day-customize")
    ui.by_text("Restore defaults")
    ui.by_text("Cancel")
    closed(ui)
    assert records(ui, "dashboard")[0]["widgets"] == order.split(",")
    ui.window.resize(735, 650)
    ui.wait("innerWidth===735")
    ui.check_size()
    ui.capture("daily-compact")
    ui.window.resize(1380, 900)
    ui.wait("innerWidth===1380")


def briefing(ui):
    before = ui.app.planner.snapshot()
    with patch.object(
        generation, "generate", return_value={"text": "One <em>suggestion</em>", "truncated": True}
    ) as generate:
        ui.click("#day-brief")
        includes(ui, ".brief-agenda", "Overlapping")
        ui.capture("daily-briefing")
        ui.by_text("Brief with AI")
        fill(ui, "#draft-provider", "openai")
        includes(ui, ".model-request", "09:00")
        assert "Team standup" not in ui.js("document.querySelector('.model-request').textContent")
        ui.click("#brief-titles")
        includes(ui, ".model-request", "Team standup")
        ui.click("#draft-go")
        includes(ui, "#dialogtitle", "Send to cloud?")
        ui.by_text("Cancel")
        ui.wait("document.querySelector('#brief-titles')?.checked")
        ui.click("#brief-titles")
        ui.click("#draft-go")
        includes(ui, "#dialogtitle", "Send to cloud?")
        exact = ui.js("document.querySelector('#dialogbody pre').textContent")
        assert "09:00" in exact
        for omitted in (
            "Team standup",
            "Review",
            "Front squat",
            "Training note",
            "Morning check-in",
            "Private event note",
        ):
            assert omitted not in exact, exact
        generate.assert_not_called()
        ui.by_text("Send once")
        includes(ui, ".brief-output", "One <em>suggestion</em>")
        assert ui.js("!!document.querySelector('#dialog .notice.truncated')")
        assert not ui.js("!!document.querySelector('.brief-output em')")
        generate.assert_called_once()
        assert generate.call_args.args[0]["prompt"] == exact
        ui.by_text("Done")
        closed(ui)
    assert ui.app.planner.snapshot() == before


def calendar(ui):
    checkbox = "#dialog[open] .event-form #keep-overlaps"
    checked = f"document.querySelector({json.dumps(checkbox)}).checked"

    def review_standup():
        # A cancelled dialog keeps its title and may retain its controls until
        # the queued close event. Only inspect the newly opened review.
        includes(ui, "#dialog[open] #dialogtitle", "Reopen event")
        includes(ui, "#dialog[open] .busy-review", "Review <em>notes</em>")
        ui.wait(f"document.querySelector({json.dumps(checkbox)})")
        assert not ui.js(checked)

    # Completing the event frees a time slot. Reopening it from either
    # checkbox must review any overlap, and cancellation leaves it completed.
    toggle = '.schedule-block [aria-label="Team standup"]'
    ui.click(toggle)
    ui.wait(f"document.querySelector({json.dumps(toggle)})?.getAttribute('aria-checked')==='true'")
    ui.click(toggle)
    review_standup()
    ui.js(f"document.querySelector({json.dumps(checkbox)}).dataset.cancelled = 'true'")
    ui.by_text("Cancel")
    closed(ui)
    assert records(ui, "event")[1]["done"]
    ui.click("#rail [data-screen=calendar]")
    ui.click('.agenda [aria-label="Complete Team standup"]')
    review_standup()
    assert not ui.js("!!document.querySelector('#dialog[open] #keep-overlaps[data-cancelled]')")
    # Save alone cannot approve even an unchanged overlap. Wait for the
    # calendar recheck to replace the original unchecked control.
    ui.js(f"document.querySelector({json.dumps(checkbox)}).dataset.unapproved = 'true'")
    ui.click("#dialog[open] #dialogactions .primary")
    ui.wait("document.querySelector('#dialog[open] #keep-overlaps:not([data-unapproved])')", 12)
    review_standup()
    assert records(ui, "event")[1]["done"]
    ui.click(checkbox)
    assert ui.js(checked)
    save(ui)
    assert not records(ui, "event")[1]["done"]
    ui.click(".agenda .busy-launch")
    ui.capture("daily-conflicts")
    ui.click(".busy-event:first-child [aria-label^=Move]")
    ui.wait("document.querySelector('.event-form [type=time]')?.value==='10:30'")
    assert records(ui, "event")[0]["time"] == "09:00"
    save(ui)
    ui.wait("!document.querySelector('.agenda .busy-launch')")
    assert records(ui, "event")[0]["time"] == "10:30"

    # Review all repeats, including one beyond the cached 40-day look-ahead.
    ui.by_text("New event")
    fill(ui, ".event-form input", "Weekly plan")
    fill(ui, ".event-form [type=time]", "13:30")
    fill(ui, ".event-form select:not([data-reminder])", "7")
    fill(ui, ".event-form [type=number]", 8)
    ui.click("#dialog[open] #dialogactions .primary")
    includes(ui, "#dialog[open] .busy-review", "Later event")
    assert len(records(ui, "event")) == 3
    ui.click(checkbox)
    assert ui.js(checked)
    fill(ui, ".event-form [type=time]", "13:45")
    assert ui.js("document.querySelector('.busy-review').hidden")
    ui.click("#dialog[open] #dialogactions .primary")
    ui.wait(f"document.querySelector({json.dumps(checkbox)})")
    assert not ui.js(checked)
    ui.click(checkbox)
    assert ui.js(checked)
    save(ui)
    assert len(records(ui, "event")) == 11

    ui.click("#rail [data-screen=today]")
    fill(ui, "#day-entry", "Call a friend at 9:30am")
    ui.click("#day-submit")
    ui.click("#dialog[open] #dialogactions .primary")
    includes(ui, ".busy-review", "Team standup")
    ui.by_text("Cancel")
    closed(ui)
    assert len(records(ui, "event")) == 11


def recovery(ui):
    ui.click("[data-widget=recovery] .block-title")
    ui.wait("document.querySelector('.iv-stage[data-view=recovery]')")
    includes(ui, ".iv-comparison", "+1h")
    ui.by_text("30 days")
    includes(ui, ".iv-comparison", "1 day")
    ui.by_text("14 days")
    includes(ui, ".iv-comparison", "+1h")
    ui.capture("daily-recovery")
    ui.by_text("Edit check-in")
    ui.click(".iv-sleep-calc summary")
    fill(ui, "[name=sleepStart]", "22:45")
    fill(ui, "[name=sleepEnd]", "06:30")
    fill(ui, "[name=sleepAwake]", "500")
    assert ui.js("document.querySelector('.iv-sleep-calc button').disabled")
    fill(ui, "[name=sleepAwake]", "15")
    ui.by_text("Use duration")
    assert ui.js("document.querySelector('[name=sleepHours]').valueAsNumber") == 7
    assert ui.js("document.querySelector('[name=sleepMinutes]').valueAsNumber") == 30
    save(ui)
    [record] = [r for r in records(ui, "recovery") if r["day"] == day()]
    assert record["sleep"] == 450 and "sleepStart" not in record


def workouts(ui):
    ui.click("#rail [data-screen=workouts]")
    includes(ui, ".progression-compare", "120 kg more")
    includes(ui, ".progression-compare", "957.99 kg")
    ui.by_text("Plan progression")
    fill(ui, ".progression-editor [type=number]", "2.5")
    includes(ui, ".progression-preview", "Weight 50 kg")
    ui.capture("daily-progression")
    # Hold the calendar move that follows a save. Its late completion must not
    # replace a message in the next editor.
    moving, release = Event(), Event()
    dispatch = ui.app.dispatch

    def delayed(name, payload):
        if name == "planner" and "mealLinks" in payload and payload["anchor"] == day(7):
            moving.set()
            assert release.wait(30)
        return dispatch(name, payload)

    with patch.object(ui.app, "dispatch", delayed):
        try:
            save(ui)
            ui.wait_event(moving)
            ui.by_text("Plan progression")
            ui.click("#dialogactions .primary")
            includes(ui, "#dialog-status", "Already on the calendar")
        finally:
            release.set()
        includes(ui, "#workouts", "1 planned")
    assert ui.js("document.querySelector('#dialog-status').textContent").startswith("Already")
    ui.by_text("Cancel")
    closed(ui)
    planned = sorted(
        (row for row in records(ui, "workout") if not row["done"]), key=lambda row: row["day"]
    )
    assert [item["weight"] for item in planned] == [42.5, 45, 47.5, 50]
    assert [item["day"] for item in planned] == [day(n * 7) for n in range(1, 5)]
    assert all(item["note"] == "" for item in planned)
    ui.by_text("Plan progression")
    ui.click("#dialogactions .primary")
    includes(ui, "#dialog-status", "Already on the calendar")
    ui.by_text("Cancel")
    closed(ui)
    assert len(records(ui, "workout")) == 7
    ui.check_size()


if __name__ == "__main__":
    with desktop_case(capture_dir=Path(sys.argv[1]) if len(sys.argv) > 1 else None) as case:
        seed(case)
        dashboard(case)
        briefing(case)
        calendar(case)
        recovery(case)
        workouts(case)
        print("Daily planning review passed")
