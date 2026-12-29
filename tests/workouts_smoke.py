"""Use a temporary private profile and synthetic entries to exercise the workout UI."""

import argparse
import json
import threading
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aether import generation, models
from tests.desktop_case import desktop_case


def exercise(ui):
    def change(selector, value):
        ui.wait("document.querySelector(" + json.dumps(selector) + ")")
        ui.js(
            "{ const el = document.querySelector(" + json.dumps(selector) + ");"
            "el.value = " + json.dumps(str(value)) + ";"
            "for (const name of ['input','change']) el.dispatchEvent(new Event(name,{bubbles:true})); }"
        )

    def fill(field, value):
        change(f"#dialog [data-workout={field}]", value)

    def active(day):
        ui.wait(
            f"""document.querySelector('.workout-day[aria-pressed="true"]')?.dataset.day==='{day}'"""
        )

    def contains(selector, text):
        ui.wait(
            "document.querySelector("
            + json.dumps(selector)
            + ")?.textContent.includes("
            + json.dumps(text)
            + ")"
        )

    def submit():
        ui.click("#dialogactions .primary")
        ui.wait("!document.querySelector('#dialog').open")

    def records(day):
        return ui.app.planner.read(day, day, day)["entries"]

    start = "2024-02-26"
    next_day = "2024-02-27"
    ui.click("#rail [data-screen=workouts]")
    ui.wait("document.querySelector('#workouts .workout-page')")
    ui.check_size()
    ui.capture("workout-empty")
    picker = ".workout-week input[type=date]"
    change(picker, start)
    active(start)
    ui.by_text("Bench press")
    for field, value in (
        ("minutes", 35),
        ("sets", 3),
        ("reps", 6),
        ("weight", 50),
        ("muscle", "chest"),
    ):
        fill(field, value)
    contains(".workout-form", "900 kg volume")
    contains(".workout-form", "60 kg est. 1RM")
    fill("weightUnit", "lb")
    converted = ui.js("document.querySelector('[data-workout=weight]').valueAsNumber")
    assert abs(converted - 110.23113) < 0.00001
    fill("weightUnit", "kg")
    ui.capture("workout-editor")
    submit()
    contains(".workout-metrics", "900 kg")
    contains(".workout-metrics", "60 kg")
    contains(".workout-muscles", "Chest")
    assert ui.js("document.querySelectorAll('.workout-bar').length") == 28
    assert ui.js("document.querySelectorAll('.workout-bar .workout-best').length") == 1
    (bench,) = records(start)
    assert bench["weight"] == 50 and bench["done"] and bench["muscle"] == "chest"
    ui.click(".workout-metric:nth-child(2)")
    contains(".workout-plot", "Estimated 1RM")
    ui.click(".workout-list [aria-label='Edit Bench press']")
    fill("reps", 11)
    assert "est. 1RM" not in ui.js("document.querySelector('.workout-form').textContent")
    fill("reps", 1)
    contains(".workout-form", "50 kg est. 1RM")
    fill("reps", 6)
    fill("note", "Comfortable pace")
    submit()
    contains(".workout-list", "Comfortable pace")
    ui.click(".workout-list .workout-toggle")
    contains(".workout-list", "Planned")
    assert not records(start)[0]["done"]
    assert not ui.js("Boolean(document.querySelector('.workout-metric'))")
    ui.click(".workout-list .workout-toggle")
    contains(".workout-metrics", "900 kg")
    ui.click(".workout-list [aria-label='Repeat Bench press']")
    fill("repeat", 4)
    contains("#dialogactions", "Plan 4 workouts")
    # Hold the requested day change. Opening another form here would capture
    # the old day and the next render would invalidate that form.
    original = ui.app.dispatch
    navigating, release = threading.Event(), threading.Event()

    def block_new_day(action, params):
        result = original(action, params)
        if action == "planner" and params.get("anchor") == next_day:
            navigating.set()
            assert release.wait(20)
        return result

    with patch.object(ui.app, "dispatch", side_effect=block_new_day):
        try:
            ui.click("#dialogactions .primary")
            ui.wait_event(navigating, 12)
            assert ui.js("!!document.querySelector('.workout-editor[open]')")
        finally:
            release.set()
        ui.wait("!document.querySelector('#dialog').open")
    active(next_day)
    planned = ui.app.planner.read(next_day, "2024-03-19")["entries"]
    assert len(planned) == 4 and not any(item["done"] for item in planned)
    assert planned[-1]["day"] == "2024-03-19"
    ui.click(".workout-list [aria-label='Delete Bench press']")
    ui.click("#dialogactions .danger")
    contains(".workout-list", "No workouts")
    assert not records(next_day) and len(records("2024-03-19")) == 1
    ui.by_text("Run")
    fill("distance", 5)
    fill("minutes", 25)
    contains(".workout-form", "5:00 / km")
    submit()
    contains(".workout-metrics", "5:00 / km")
    change('.workout-filters [aria-label="Display units"]', "mi")
    contains(".workout-metrics", "8:03 / mi")
    assert records(next_day)[0]["distanceUnit"] == "km"
    ui.click(".workout-report [data-choice=history]")
    contains(".workout-history", "Bench press")
    contains(".workout-history", "Run")
    ui.click(".workout-history [aria-label='Repeat Bench press']")
    assert ui.js("document.querySelector('[data-workout=day]').value") == next_day
    ui.click("#close")
    assert len(records(next_day)) == 1
    # Local test fixtures give the chart a history without shipping sample logs.
    ui.app.planner.save(
        [
            {
                **{k: v for k, v in bench.items() if k != "id"},
                "day": (date.fromisoformat(start) - timedelta(days=2 * i)).isoformat(),
                "weight": 50 - (i // 2) * 2.5,
                "sets": 2 + i % 3,
            }
            for i in range(1, 14)
        ]
    )
    change(picker, start)
    active(start)
    ui.wait("document.querySelectorAll('.workout-bar .workout-value').length>5")
    ui.check_size()
    if ui.js("innerWidth") > 1200:
        ui.window.resize(1380, 1120)
        ui.wait("innerHeight>1040")
    ui.wait("document.querySelector('#toast').hidden", 8)
    ui.capture("workouts")
    # Explicit prompts get the selected model, effort and global style.
    # No existing history, weights or measurements are implicitly included.
    ui.click("#rail [data-screen=chat]")
    ui.click("#sidebar [data-screen=instructions]")
    ui.by_text("No emojis")
    ui.click("#instructions-save")
    ui.wait("document.querySelector('#instructions .chip')?.textContent==='All models'")
    ui.app.dispatch("privacy", {"cloud": True})
    ui.app.dispatch("key", {"provider": "openai", "key": "synthetic"})
    ui.app.dispatch("cloud-model-add", {"provider": "openai", "model": "gpt-example"})
    ui.click("#privacy")
    ui.wait("document.querySelector('#privacyPage .keyrow')")
    ui.click("#sidebar [data-screen=today]")
    ui.click("#rail [data-screen=workouts]")
    change(picker, start)
    active(start)
    before = records(start)
    other = records(next_day)
    proposal = [
        {
            "name": "Walk",
            "day": start,
            "minutes": 20,
            "type": "cardio",
            "done": True,
            "weight": 220,
        },
        {"name": "Stretch", "day": next_day, "minutes": 10, "type": "mobility"},
    ]
    with patch.object(
        generation, "generate", return_value={"text": json.dumps({"items": proposal})}
    ) as generate:
        ui.by_text("Plan with AI")
        ui.write("#workout-request", "Schedule a walk and a stretch.")
        change("#draft-provider", "openai")
        change("#draft-model", "gpt-example")
        change("#dialog .effort-slider", "3")
        ui.click("#draft-go")
        ui.wait("document.querySelector('#dialogtitle').textContent==='Send to cloud?'")
        preview = ui.js("document.querySelector('#dialogbody pre').textContent")
        assert preview.count("Do not use emojis.") == 1 and "Schedule a walk" in preview
        assert "Bench press" not in preview and "Comfortable pace" not in preview
        generate.assert_not_called()
        ui.by_text("Send once")
        ui.wait("document.querySelectorAll('.workout-suggestion').length===2")
        payload = generate.call_args.args[0]
        assert payload["prompt"] == preview and payload["model"] == "gpt-example"
        assert payload["options"] == {"effort": "high"}
        assert records(start) == before and records(next_day) == other
        ui.click(".workout-suggestion:last-child input[type=checkbox]")
        ui.write(".workout-suggestion input[type=text]", "Easy walk")
        with patch.object(ui.app, "dispatch", wraps=ui.app.dispatch) as calls:
            ui.click("#workout-approve")
            ui.wait("!document.querySelector('#dialog').open")
            # Saving on the same day should refresh the planner exactly once.
            assert [c.args[0] for c in calls.call_args_list].count("planner") == 1
        planned = [x for x in records(start) if x["name"] == "Easy walk"]
        assert len(planned) == 1 and not planned[0]["done"] and planned[0]["weight"] == 0
        assert records(next_day) == other
        # A draft outside the requested range is rejected before review.
        generate.return_value = {"text": json.dumps([{**proposal[0], "day": "2099-05-12"}])}
        ui.by_text("Plan with AI")
        ui.write("#workout-request", "Schedule a walk")
        change("#draft-provider", "openai")
        change("#draft-model", "gpt-example")
        ui.click("#draft-go")
        ui.by_text("Send once")
        ui.wait("document.querySelector('#dialog-status').textContent.includes('unexpected date')")
        assert not ui.js("!!document.querySelector('#workout-approve')")
        assert len(records(start)) == len(before) + 1
        ui.click("#close")
    # A temporary local model receives the same style once and returns a
    # structured draft. Cancelling the approval or review writes nothing.
    uid = "a" * 64
    installed = dict(
        id=uid, file="Pine.gguf", repo="Sample", size=64 << 20, kind="chat", category="gguf"
    )
    count = len(records(start))
    with (
        patch.object(
            ui.app.hub,
            "inventory",
            return_value=[dict(installed, id="b" * 64, file="Elm.gguf"), installed],
        ),
        patch.object(ui.app.hub, "_installed", return_value=(SimpleNamespace(**installed), None)),
        patch.object(ui.app.hub, "catalog", return_value=[]),
        patch.object(ui.app.hub, "hardware", return_value={"llama_server": True}),
        patch.object(models, "_memory", return_value=(8 << 30, 4 << 30)),
        patch.object(models, "ModelHub") as worker,
        patch.object(
            generation, "_local_chat", return_value={"text": json.dumps(proposal)}
        ) as draft,
    ):
        ui.by_text("Plan with AI")
        ui.write("#workout-request", "Two activities this week")
        ui.wait(
            "document.querySelector('#draft-model')?.textContent.includes('Pine.gguf')",
            15,
        )
        change("#draft-model", uid)
        ui.click("#draft-go")
        ui.wait("document.querySelector('#dialogtitle').textContent==='Run local models?'")
        ui.click("#close")
        ui.wait("document.querySelector('#workout-request')?.value==='Two activities this week'")
        assert ui.js("document.querySelector('#draft-model').value") == uid
        draft.assert_not_called()
        ui.click("#draft-go")
        ui.by_text("Run locally")
        ui.wait("document.querySelector('#workout-approve')")
        assert draft.call_args.kwargs["structured"] is True
        assert draft.call_args.args[2].count("Do not use emojis.") == 1
        assert worker.return_value.start.call_args.args[0] == uid
        worker.return_value.stop.assert_called_once()
        ui.click("#close")
        assert len(records(start)) == count
    ui.window.resize(720, 580)
    ui.wait("innerWidth<=720")
    ui.check_size()
    ui.capture("workouts-compact")
    ui.click("#rail .rail-look")
    ui.wait("document.querySelector('#appearance').open")
    ui.check_size()
    ui.click("#look-close")
    ui.by_text("Add workout")
    ui.wait("document.querySelector('.workout-editor').open")
    assert ui.js("{const b=document.querySelector('#dialogbody'); b.scrollWidth<=b.clientWidth+2}")
    ui.click("#close")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    with desktop_case(capture_dir=args.capture) as desktop:
        exercise(desktop)
    print("Workout smoke checks passed.")
