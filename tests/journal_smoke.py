"""Drive journal CRUD and selection through the real renderer, using fake model responses."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

from aether import generation
from tests.desktop_case import desktop_case


def exercise(ui):
    def change(selector, value):
        ui.js(
            "{ const el=document.querySelector(" + json.dumps(selector) + ");"
            "el.value=" + json.dumps(value) + ";"
            "for (const name of ['input','change']) el.dispatchEvent(new Event(name,{bubbles:true})); }"
        )

    def contains(selector, text):
        ui.wait(
            "document.querySelector("
            + json.dumps(selector)
            + ")?.textContent.includes("
            + json.dumps(text)
            + ")"
        )

    def records():
        return ui.app.planner.read("2024-01-01", "2024-04-16")["entries"]

    def select_note(title):
        ui.click(f".journal-item input[aria-label^='{title}']")

    day = "2024-04-16"
    nav = "#rail [data-screen=journal]"
    ui.click(nav)
    ui.wait("document.querySelector('.journal-empty')")
    ui.check_size()
    ui.by_text("New note")
    change("#journal-day", day)
    change("#journal-name", "Hill intervals")
    change("#journal-note", "An easy start helped on the climb. #Run #Outdoors")
    contains(".journal-editor", "#run")
    ui.click("#dialogactions .primary")
    contains(".journal-detail", "Hill intervals")
    ui.wait("!document.querySelector('#dialog').open")
    assert records()[0]["day"] == day

    # Local fixtures cover shared tags, unrelated notes, a workout and a long-range search.
    ui.app.planner.save(
        [
            {
                "kind": "journal",
                "day": "2024-04-14",
                "name": "Easy pace",
                "note": "Slower on hills. #run #outdoors",
            },
            {
                "kind": "journal",
                "day": "2024-04-12",
                "name": "Cadence drills",
                "note": "Shortened my stride. #run",
            },
            {
                "kind": "journal",
                "day": "2024-04-10",
                "name": "Morning walk",
                "note": "Walked in the park. #outdoors",
            },
            {
                "kind": "journal",
                "day": "2024-04-09",
                "name": "Stretching",
                "note": "Unselected material. #mobility",
            },
            {
                "kind": "journal",
                "day": "2024-02-05",
                "name": "Winter training",
                "note": "Older notes. #run",
            },
            {
                "kind": "workout",
                "day": day,
                "name": "Trail run",
                "type": "cardio",
                "minutes": 35,
                "done": True,
                "sets": 0,
                "reps": 0,
                "weight": 0,
                "weightUnit": "kg",
                "distance": 5,
                "distanceUnit": "km",
                "note": "Workout detail",
            },
        ]
    )
    change(".journal-nav input[type=date]", day)
    ui.wait("document.querySelectorAll('.journal-node').length===4")
    ui.wait("document.querySelector('#toast').hidden", 8)
    assert ui.js("document.querySelectorAll('.journal-item').length") == 5
    assert ui.js("document.querySelectorAll('.journal-exercise').length") == 1
    ui.window.resize(1380, 1040)
    ui.wait("innerHeight>1000")
    ui.check_size()
    ui.capture("journal")
    ui.click(".journal-node")
    contains(".journal-detail", "Easy pace")
    ui.click(".journal-node")
    contains(".journal-detail", "Hill intervals")
    ui.click(".journal-exercise")
    contains(".workout-list", "Trail run")
    ui.click(nav)
    contains(".journal-detail", "Hill intervals")

    ui.write("#journal-search", "#RUN")
    assert ui.js("document.querySelectorAll('.journal-item').length") == 3
    change(".journal-nav select", "90")
    ui.wait("document.querySelectorAll('.journal-item').length===4")
    ui.write("#journal-search", "2024-04-12")
    contains(".journal-detail", "Cadence drills")
    ui.write("#journal-search", "does not match")
    contains(".journal-empty", "No notes match")
    ui.by_text("Clear search")

    select_note("Select Hill intervals")
    select_note("Select Easy pace")
    before = records()
    with (
        patch.object(generation, "discover", return_value=["local-test"]),
        patch.object(
            generation,
            "generate",
            return_value={"text": "<b>Plain model response</b>", "truncated": True},
        ) as model,
    ):
        ui.by_text("Ask selected (2)")
        ui.wait("document.querySelector('.model-request')?.open")
        change("#journal-question", "What felt easier?")
        change("#draft-provider", "ollama")
        ui.by_text("Scan local models")
        ui.wait("!document.querySelector('#draft-go').disabled")
        preview = ui.js("document.querySelector('.model-request pre').textContent")
        question = json.loads(preview.splitlines()[-1])
        assert set(question) == {"question", "notes"}
        assert question["question"] == "What felt easier?"
        assert [e["title"] for e in question["notes"]] == ["Hill intervals", "Easy pace"]
        assert all(set(e) == {"date", "title", "text"} for e in question["notes"])
        for text in (
            "Cadence drills",
            "Workout detail",
            "Trail run",
            "Unselected material",
            "Winter training",
        ):
            assert text not in preview
        model.assert_not_called()
        ui.capture("journal-question")
        ui.click("#draft-go")
        contains(".journal-answer", "<b>Plain model response</b>")
        assert ui.js("!!document.querySelector('#dialog .notice.truncated')")
        assert not ui.js("Boolean(document.querySelector('.journal-answer b'))")
        assert model.call_args.args[0]["prompt"] == preview
        assert not model.call_args.args[0].get("history")
        ui.by_text("Done")
        assert records() == before
        model.reset_mock()

        # No API connections are used. A mocked provider checks the per-request confirmation path.
        ui.click("#privacy")
        ui.click("button.switch")
        ui.click("#dialogactions .primary")
        ui.wait("document.querySelector('.switch.enabled')")
        ui.write(".keyrow input", "sample-inert-value")
        ui.click(".keyrow button")
        ui.wait('document.querySelector(".keyrow input").placeholder.includes("added")')
        ui.click(nav)
        ui.by_text("Ask about this note")
        change("#draft-provider", "openai")
        cloud_preview = ui.js("document.querySelector('.model-request pre').textContent")
        assert "Hill intervals" in cloud_preview and "Easy pace" not in cloud_preview
        ui.click("#draft-go")
        contains("#dialogtitle", "Send to cloud")
        assert ui.js("document.querySelector('#dialogbody pre').textContent") == cloud_preview
        model.assert_not_called()
        ui.by_text("Cancel")
        ui.wait("document.querySelector('#draft-go')")
        model.assert_not_called()
        ui.click("#draft-go")
        ui.by_text("Send once")
        contains(".journal-answer", "Plain model response")
        assert model.call_count == 1
        assert model.call_args.args[0]["prompt"] == cloud_preview
        assert "history" not in model.call_args.args[0]
        ui.by_text("Done")
        assert records() == before

    ui.click(".journal-detail [aria-label='Edit note']")
    change("#journal-name", "Hills revisited")
    change("#journal-note", "Tried a new route. #run #Outdoors")
    ui.click("#dialogactions .primary")
    contains(".journal-detail", "Hills revisited")
    assert len(records()) == len(before)
    ui.window.resize(720, 580)
    ui.wait("innerWidth<=720")
    ui.check_size()
    ui.click("#rail .rail-look")
    ui.wait("document.querySelector('#appearance').open")
    ui.check_size()
    ui.click("#look-close")
    ui.click(".journal-detail [aria-label='Delete note']")
    ui.click("#dialogactions .danger")
    ui.wait("!document.querySelector('.journal-feed').textContent.includes('Hills revisited')")
    assert len(records()) == len(before) - 1
    assert any(e["kind"] == "workout" for e in records())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    with desktop_case(capture_dir=args.capture) as desktop:
        exercise(desktop)
    print("Journal smoke checks passed.")
