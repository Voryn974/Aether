"""Exercise the Full planner in Qt with temporary data and simulated local AI."""

import argparse
import json
import threading
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from aether import generation
from tests.desktop_case import desktop_case


def exercise(ui):
    from PySide6.QtTest import QTest

    click, wait, js, write = ui.click, ui.wait, ui.js, ui.write
    day = date.today()
    today = day.isoformat()
    tomorrow = (day + timedelta(days=1)).isoformat()

    def records(kind):
        entries = ui.app.planner.read(today, tomorrow, today)["entries"]
        return [item for item in entries if item["kind"] == kind]

    def quick(text):
        wait("document.querySelector('#day-entry') && !document.querySelector('#dialog').open")
        write("#day-entry", text)
        click("#day-submit")

    def close():
        click("#close")
        wait("!document.querySelector('#dialog').open")

    def select(selector, value):
        js(
            "{const el=document.querySelector(" + json.dumps(selector) + ");"
            "el.value=" + json.dumps(value) + ";"
            "el.dispatchEvent(new Event('change',{bubbles:true}))}"
        )

    def dialog(name):
        wait(
            "document.querySelector('#dialog[open] #dialogtitle')?.textContent==="
            + json.dumps(name)
        )

    def save():
        click("#dialogactions .primary")
        wait("!document.querySelector('#dialog').open")

    def undo():
        click(".undo-action")
        wait("!document.querySelector('.undo-action')")

    def dashboard():
        click("#sidebar [data-screen=today]")
        wait("document.querySelector('#day-entry')")

    def status(text):
        wait("document.querySelector('.water-block')?.innerText.includes(" + json.dumps(text) + ")")

    # Parse fractions, words, bare verbs and an unmeasured drink.
    quick("I drank two bottles of water")
    dialog("Add water")
    assert js("document.querySelector('#water-quantity').value === ''")
    click("#dialogactions .primary")
    assert js("document.querySelector('#dialog').open")
    assert not records("water")
    close()
    quick("250ml water")
    dialog("Add water")
    select("#dialogbody select", "ml")
    assert js("document.querySelector('#water-quantity').valueAsNumber") == 250
    select("#dialogbody select", "oz")
    submitted = js("document.querySelector('#water-quantity').value")
    entered, finish = threading.Event(), threading.Event()
    send = ui.app.dispatch

    def hold_water(action, payload):
        if action == "planner-save":
            entered.set()
            assert finish.wait(20)
        return send(action, payload)

    with patch.object(ui.app, "dispatch", side_effect=hold_water):
        try:
            click("#dialogactions .primary")
            ui.wait_event(entered, 12)
            write("#water-quantity", "1")
            select("#dialogbody select", "ml")
        finally:
            finish.set()
        wait("!document.querySelector('#dialog').open")
    wait("document.querySelector('.undo-bar .truncate')")
    assert js("document.querySelector('.undo-bar .truncate').textContent") == (
        submitted + " fl oz of water added"
    )
    assert [w["ml"] for w in records("water")] == [250]
    undo()
    quick("1/2 cup of water")
    dialog("Add water")
    assert js("document.querySelector('#water-quantity').valueAsNumber") == 4
    save()
    assert [w["ml"] for w in records("water")] == [118]
    undo()
    assert not records("water")
    quick("I drank two cups of water")
    dialog("Add water")
    assert js("document.querySelector('#water-quantity').valueAsNumber") == 16
    save()
    status("25% of goal")
    write("#day-entry", "Help me plan a garden")
    for expected in ("50% of goal", "75% of goal", "Target reached"):
        click(".water-block button[aria-label='Add 16 fl oz of water']")
        status(expected)
    assert [w["ml"] for w in records("water")] == [473] * 4
    assert js("document.querySelector('#day-entry').value") == "Help me plan a garden"
    ui.by_text("Ask Aether")
    wait("document.querySelector('#prompt').value==='Help me plan a garden'")
    assert not ui.app.jobs.tasks
    dashboard()

    # A single batch creates and undoes the food and water entries together.
    quick("Call a friend at 10am and go to gym at 3pm")
    wait("document.querySelectorAll('.event-form').length===2")
    assert (
        js(
            "[...document.querySelectorAll('.event-form')].map(x=>x.querySelector('[type=time]').value)"
            ".join(',')"
        )
        == "10:00,15:00"
    )
    save()
    assert len(records("event")) == 2
    undo()
    assert not records("event")
    quick("6 oz of chicken breast and 8 oz of water")
    dialog("Review food and water")
    assert js("document.querySelectorAll('.food-item').length") == 1
    assert js("document.querySelector('.food-item [data-nutrient=kcal]').valueAsNumber") == 281
    assert js("document.querySelector('.food-item [data-nutrient=protein]').valueAsNumber") == 52.8
    assert js("document.querySelector('#water-quantity').valueAsNumber") == 8
    ui.capture("planner-intake")
    save()
    assert len(records("food")) == 1
    assert [w["ml"] for w in records("water")] == [473] * 4 + [237]
    undo()
    assert not records("food")
    assert len(records("water")) == 4

    # The manual path remains usable offline, with no automatic estimate.
    click(".energy-block .tiny-add")
    ui.by_text("Manual entry")
    dialog("Review food")
    write(".food-item [placeholder='Food or meal']", "Bean soup")
    write(".food-item [placeholder=Portion]", "1 bowl")
    write(".food-item [data-nutrient=kcal]", "155")
    write(".food-item [data-nutrient=protein]", "8.5")
    save()
    [meal] = records("food")
    assert (meal["source"], meal["kcal"], meal["protein"]) == ("Manual entry", 155, 8.5)
    undo()
    quick("Ate 3 oz salmon")
    dialog("Review food")
    save()
    assert "salmon" in records("food")[0]["name"].lower()
    quick("Team meeting 11-1pm")
    dialog("Review event")
    assert (
        js("[...document.querySelectorAll('.event-form [type=time]')].map(x=>x.value).join(',')")
        == "11:00,13:00"
    )
    close()
    quick("Pay rent tomorrow, then buy fruit")
    wait("document.querySelectorAll('.event-form').length===2")
    assert (
        js("[...document.querySelectorAll('.event-form [type=date]')].map(x=>x.value).join(',')")
        == tomorrow + "," + tomorrow
    )
    save()
    assert [r["day"] for r in records("event")] == [tomorrow, tomorrow]

    # A repeat phrase keeps its title and saves every reviewed date.
    quick("Swim every day at 6am")
    dialog("Review event")
    assert js("document.querySelector('.event-form input').value") == "Swim"
    write("#dialogbody [type=number]", "3")
    save()
    entries = ui.app.planner.read(today, (day + timedelta(days=9)).isoformat())["entries"]
    assert sorted(e["day"] for e in entries if e.get("name") == "Swim") == [
        (day + timedelta(days=n)).isoformat() for n in range(3)
    ]
    undo()
    quick("Standup every weekday at 9am")
    wait("document.querySelector('#toast')?.textContent.includes('every Monday')")
    assert not js("document.querySelector('#dialog').open")
    assert js("document.querySelector('#day-entry').value") == "Standup every weekday at 9am"

    # Filling in a food out of order must not move the cursor back to its name.
    js(
        "{const el=document.querySelector('#day-entry');el.value='';el.dispatchEvent(new Event('input'))}"
    )
    ui.by_text("Log food")
    ui.by_text("Manual entry")
    dialog("Review food")
    js("document.querySelector('[data-nutrient=kcal]').focus()")
    write("[data-nutrient=kcal]", "300")
    js(
        "document.querySelector('[data-nutrient=kcal]')"
        ".dispatchEvent(new Event('change',{bubbles:true}))"
    )
    assert js("document.activeElement.dataset.nutrient") == "kcal"
    assert js("document.querySelector('#dialogbody').innerText.includes('Calories 300 kcal')")
    click("#confirm-food")
    assert js("document.querySelector('#dialog').open")
    close()

    # A new habit, a running timer and the Meal plan shortcut on Today.
    ui.by_text("New habit")
    write("#dialogbody input", "Read a chapter")
    save()
    click(".habit-block .round-check")
    wait("document.querySelector('.habit-block .checked')")
    assert len(records("check")) == 1
    click(".focus-start")
    click(".focus-block [aria-label=Pause]")
    click(".focus-block [aria-label=Resume]")
    click(".focus-block [aria-label='Cancel timer']")
    assert not records("focus")
    ui.check_size()
    ui.capture("planner-today")
    click(".energy-block .inline-more")
    wait("!!document.querySelector('.meal-layout')")
    assert len(records("food")) == 1

    # Future hydration and workout completion must be blocked in all entry points.
    ui.app.planner.save(
        [
            dict(
                kind="workout",
                day=tomorrow,
                name="Cycling",
                type="cardio",
                minutes=30,
                sets=0,
                reps=0,
                weight=0,
                weightUnit="kg",
                distance=10,
                distanceUnit="km",
                note="",
                done=False,
            ),
            dict(kind="recovery", day=today, sleep=480, hr=60, hrv=30, energy=3, stress=2, note=""),
        ]
    )
    dashboard()
    click(f".ribbon-date[aria-label='{tomorrow}']")
    wait("document.querySelector('.schedule-block [aria-label=Cycling]')?.disabled")
    assert js("document.querySelectorAll('.sip:disabled').length") == 3
    quick("250 ml water")
    dialog("Add water")
    assert js("document.querySelector('#dialogbody [type=date]').value") == ""
    assert js("document.querySelector('#dialogbody [type=date]').max") == today
    close()
    click("#rail [data-screen=food]")
    wait("document.querySelector('#food [aria-label^=\"Add 16 fl oz\"]')?.disabled")
    click("#rail [data-screen=calendar]")
    wait("document.querySelector('.agenda [aria-label=\"Complete Cycling\"]')?.disabled")
    click(".calendar-panel .secondary")
    wait("document.querySelector('.agenda')?.innerText.includes('Recovery recorded')")
    ui.by_text("Recovery recorded")
    wait("!!document.querySelector('.iv-stage[data-view=recovery]')")
    click("#rail [data-screen=calendar]")
    ui.by_text("Plan with AI")
    dialog("Plan with AI")
    close()
    ui.by_text("New event")
    write(".event-form input", "Design review")
    select("#dialogbody select:not([data-reminder])", "7")
    save()
    assert [e["name"] for e in records("event")].count("Design review") == 1
    next_week = (day + timedelta(days=7)).isoformat()
    entries = ui.app.planner.read(today, next_week)["entries"]
    assert sorted(
        e["day"] for e in entries if e["kind"] == "event" and e["name"] == "Design review"
    ) == [today, next_week]
    ui.check_size()

    # A local lookup finishing after navigation or Stop must leave the new UI alone.
    dashboard()
    started = threading.Event()
    release = threading.Event()
    finished = threading.Event()
    dispatch = ui.app.dispatch
    calls = []

    def delayed(action, payload):
        if action == "nutrition":
            calls.append(payload["text"])
            if payload["text"] in {"1 cup rice", "Unknown test meal"}:
                started.set()
                if not release.wait(timeout=10):
                    raise AssertionError("Timed out waiting for the UI to cancel")
                finished.set()
        return dispatch(action, payload)

    def await_local_lookup():
        for _ in range(200):
            if started.is_set():
                return
            QTest.qWait(30)
        raise AssertionError("No local lookup")

    def release_lookup():
        release.set()
        ui.wait_event(finished)
        QTest.qWait(300)
        started.clear()
        release.clear()
        finished.clear()

    # Fake model output is never sent over the network.
    fake = {
        "text": json.dumps(
            {
                "items": [
                    {
                        "name": "apple",
                        "serving": "1",
                        "kcal": 999,
                        "protein": 0,
                        "carbs": 0,
                        "fat": 0,
                    }
                ]
                * 12
            }
        )
    }
    with (
        patch.object(ui.app, "dispatch", side_effect=delayed),
        patch.object(
            ui.app.hub,
            "running",
            return_value={"status": "tested", "id": "a" * 64, "model": "aether-local"},
        ),
        patch.object(ui.app.hub, "local_key", return_value="simulated"),
        patch.object(generation, "generate", return_value=fake) as simulate,
    ):
        quick("1 cup rice")
        await_local_lookup()
        click("#rail [data-screen=calendar]")
        wait("document.querySelector('.agenda')")
        release_lookup()
        assert not js("document.querySelector('#dialog').open")
        click("#privacy")
        wait("document.querySelector('#privacyPage .switch')")
        assert "Standard keeps its planner" in js(
            "document.querySelector('#privacyPage').innerText"
        )
        before = records("food")
        assert before
        ui.by_text("Erase planner")
        dialog("Erase planner data?")
        details = js("document.querySelector('#dialogbody').innerText")
        assert "Standard only" in details and "Protected profiles stay unchanged" in details
        assert "Backups" in details
        click("#dialogactions .secondary")
        wait("!document.querySelector('#dialog').open")
        assert records("food") == before
        dashboard()
        click(".energy-block .tiny-add")
        wait("document.querySelector('#food-text')")
        write("#food-text", "Unknown test meal")
        ui.by_text("Use AI")
        click("#draft-go")
        await_local_lookup()
        close()
        ui.by_text("New habit")
        release_lookup()
        dialog("New habit")
        close()
        assert "1 apple" not in calls
        click(".energy-block .tiny-add")
        wait("document.querySelector('#food-text')")
        write("#food-text", "Twelve small snacks")
        ui.by_text("Use AI")
        click("#draft-go")
        wait("document.querySelectorAll('.food-item').length===12", 10)
        assert calls.count("1 apple") == 12
        assert js(
            "[...document.querySelectorAll('[data-nutrient=kcal]')].every(x=>x.valueAsNumber===95)"
        )
        close()
        assert simulate.call_count == 2
        assert len(records("food")) == 1
    # A user can open Today while the worker is still clearing the database.
    # Load the old habit first and confirm it disappears without a second visit.
    erasing, finish = threading.Event(), threading.Event()

    def delayed_erase(action, payload):
        if action == "planner-clear":
            erasing.set()
            assert finish.wait(15)
        return dispatch(action, payload)

    click("#privacy")
    with patch.object(ui.app, "dispatch", delayed_erase):
        ui.by_text("Erase planner")
        dialog("Erase planner data?")
        try:
            click("#dialogactions .danger")
            ui.wait_event(erasing)
            dashboard()
            wait("document.querySelector('.habit-block')?.innerText.includes('Read a chapter')")
        finally:
            finish.set()
        wait("document.querySelector('#toast').textContent === 'Planner data erased.'")
        assert js("!!document.querySelector('.habit-block')")
        assert not js("document.querySelector('.habit-block').innerText.includes('Read a chapter')")
        assert not records("food") and not records("water")
    print("Planner smoke passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    with desktop_case(capture_dir=args.capture, isolated=True) as window:
        exercise(window)
