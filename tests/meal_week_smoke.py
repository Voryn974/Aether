"""Exercise a real temporary Full profile. All AI output is synthetic, with no network access."""

import argparse
import json
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtTest import QTest

from aether import generation, models
from aether.genio import Call
from tests.desktop_case import desktop_case
from tests.test_planner import MEAL


def exercise(ui):
    click, text, write, wait, js = ui.click, ui.by_text, ui.write, ui.wait, ui.js

    def title(value):
        wait(
            "document.querySelector('#dialog[open] #dialogtitle')?.textContent==="
            + json.dumps(value)
        )

    def closed():
        wait("!document.querySelector('#dialog').open")

    def records(kind):
        return [item for item in ui.app.planner.snapshot()["entries"] if item["kind"] == kind]

    def select(selector, value):
        js(
            "{const el=document.querySelector(" + json.dumps(selector) + ");"
            "el.value="
            + json.dumps(value)
            + ";for(const n of ['input','change']) el.dispatchEvent(new Event(n,{bubbles:true}));}"
        )

    def capture(name):
        ui.check_size()
        assert js(
            "document.querySelector('#dialogbody').scrollWidth <= document.querySelector('#dialogbody').clientWidth + 2"
        )
        QTest.qWait(750)
        ui.capture(name)

    now = date.today()
    start = (now - timedelta(days=now.weekday())).isoformat()
    [original] = ui.app.planner.save(
        [
            {
                **MEAL,
                "day": start,
                "slot": "lunch",
                "name": "Family lunch",
                "ingredients": "30 g rolled oats",
            }
        ]
    )
    click('#rail [data-screen="meals"]')
    text("Preferences")
    write("[name=mealAvoid]", "sesame")
    write("[name=mealPrefer]", "rolled oats")
    text("Save preferences")
    closed()
    [prefs] = records("mealPrefs")
    assert prefs["avoid"] == "sesame"
    click('[aria-label="Edit daily goals"]')
    for name, value in [("kcal", 2140), ("protein", 75), ("carbs", 255), ("fat", 77)]:
        write(f"[data-nutrient={name}]", str(value))
    text("Save goals")
    closed()
    assert ui.app.planner.snapshot()["goals"]["protein"] == 75

    text("Pantry")
    for name, value, days in [
        ("rolled oats", 25, -1),
        ("rolled oats", 200, 4),
        ("Private stock", 80, 8),
    ]:
        text("Add stock")
        write("[name=stockName]", name)
        write("[name=stockAmount]", str(value))
        select("[name=stockUnit]", "g")
        write("[name=stockExpiry]", (now + timedelta(days=days)).isoformat())
        text("Add to pantry")
        closed()
    wait("document.querySelectorAll('.pantry-item').length===3")
    assert js("document.querySelector('.pantry-list').innerText.includes('Expired')")
    wait("document.getElementById('toast').hidden", 8)
    capture("pantry")
    click('[aria-label="Record use of Private stock"]')
    write("[name=stockUsed]", "10")
    text("Update stock")
    closed()
    assert records("pantry")[-1]["amount"] == 70
    inventory = records("pantry")
    text("Week")
    text("Build week")
    title("Build a week")
    capture("builder")
    text("Use recipes")
    title("Review suggested meals")
    assert len(records("meal")) == 1
    assert js("document.querySelectorAll('.week-card').length") == 20
    assert js(
        "document.querySelector('.week-tabs [aria-pressed=true]').textContent.includes('2 of 2')"
    )
    click(".week-fields summary")
    write("[name=weeklyName]", "Maple breakfast")
    write("[name=weeklyPortions]", "1.5")
    write(".week-fields textarea", "20 g sesame")
    assert js("document.querySelector('#dialogactions .primary').disabled")
    write(".week-fields textarea", "40 g rolled oats")
    text("Estimate locally")
    text("Use estimate")
    assert js("document.querySelector('[name=weeklyKcal]').valueAsNumber===152")
    assert js(
        "document.querySelector('.week-fields input[maxlength=\"512\"]').value.includes('USDA FDC')"
    )
    click(".week-fields summary")
    click(".week-tab:nth-child(2)")
    click(".week-tab:first-child")
    assert js("document.querySelector('[name=weeklyName]').value") == "Maple breakfast"
    capture("proposal")
    ui.window.resize(720, 580)
    wait("innerWidth<=720")
    capture("proposal-small")
    text("Review additions")
    title("Confirm meal plan")
    assert js("document.querySelector('.week-confirm').innerText.includes('60 g rolled oats')")
    assert records("meal") == [original]
    capture("review-small")
    click("#dialogactions .primary")
    title("Meal plan updated")
    assert len(records("meal")) == 21 and not records("food")
    text("Undo additions")
    closed()
    assert records("meal") == [original]
    assert records("pantry") == inventory

    ui.window.resize(1380, 900)
    wait("innerWidth>1100")
    text("Build week")
    text("Use recipes")
    text("Review additions")
    title("Confirm meal plan")
    [outside] = ui.app.planner.save([{**MEAL, "day": start}])
    click("#dialogactions .primary")
    wait("document.getElementById('dialog-status').textContent.includes('already filled')")
    assert records("meal") == [original, outside]
    ui.app.planner.delete([outside["id"]])
    click("#dialogactions .primary")
    title("Meal plan updated")
    assert records("meal")[0] == original
    assert len(records("meal")) == 21
    assert records("pantry") == inventory and not records("food")
    text("Open calendar")
    click('.meal-calendar-entry [aria-label="Log Family lunch"]')
    title("Log meal")
    assert not records("food")
    write("#dialogbody input[type=number]", "0.5")
    text("Add to food log")
    closed()
    [logged] = records("food")
    assert logged["day"] == start and logged["kcal"] == 170
    click('#rail [data-screen="meals"]')
    text("Overview")
    wait("document.querySelector('.meal-comparison')?.innerText.includes('525 g')")
    capture("overview")
    text("Grocery list")
    wait("document.querySelector('.meal-list')?.innerText.includes('1 expired')")
    wait("document.getElementById('toast').hidden", 8)
    capture("shopping")
    click('.meal-shopping-row button[aria-label^="Add pantry stock"]')
    title("Add stock")
    assert js("document.querySelector('[name=stockAmount]').valueAsNumber>0")
    click("#close")
    assert records("pantry") == inventory

    # A meal eaten much earlier than planned still offers one linked update.
    later = (now + timedelta(days=60)).isoformat()
    ui.app.planner.save([{**MEAL, "day": later, "name": "Later meal"}])
    text("Week")
    select(".meal-week-bar input", later)
    click('[aria-label="Log Later meal"]')
    text("Add to food log")
    closed()
    click('[aria-label="Update log for Later meal"]')
    title("Update logged meal")
    click("#close")
    click('#rail [data-screen="calendar"]')
    click('.meal-calendar-entry [aria-label="Update log for Later meal"]')
    title("Update logged meal")
    text("Update log")
    closed()
    assert len(records("food")) == 2

    # Simulate a connected model locally and intercept generation before any transport.
    click("#rail [data-screen=chat]")
    click("#sidebar [data-screen=instructions]")
    text("No emojis")
    click("#instructions-save")
    wait("document.querySelector('#instructions .chip')?.textContent==='All models'")
    ui.app.dispatch("privacy", {"cloud": True})
    ui.app.dispatch("key", {"provider": "openai", "key": "synthetic"})
    ui.app.dispatch("cloud-model-add", {"provider": "openai", "model": "gpt-example"})
    click("#privacy")
    wait("document.querySelector('#privacyPage .keyrow')")
    click("#sidebar [data-screen=today]")
    click('#rail [data-screen="meals"]')
    baseline = ui.app.planner.snapshot()
    suggestion = {
        "name": "Sesame snack",
        "ingredients": ["1 tsp sesame", "1 apple"],
        "instructions": "Mix.",
        "kcal": 100,
        "protein": 1,
        "fat": 3,
        "carbs": 20,
    }
    with patch.object(
        generation, "generate", return_value={"text": json.dumps({"items": [suggestion]})}
    ) as sent:
        text("Plan with AI")
        title("Plan with AI")
        select("#draft-provider", "openai")
        select("#draft-model", "gpt-example")
        select("#dialog .effort-slider", "3")
        click("#draft-go")
        title("Send to cloud?")
        preview = js("document.querySelector('#dialogbody pre').textContent")
        assert preview.count("Do not use emojis.") == 1
        assert all(
            s not in preview
            for s in ["sesame", "2140", "rolled oats", "Private stock", "Family lunch"]
        )
        sent.assert_not_called()
        text("Cancel")
        title("Plan with AI")
        sent.assert_not_called()
        click("[name=shareMealGoals]")
        click("[name=shareMealPrefs]")
        click("#draft-go")
        title("Send to cloud?")
        preview = js("document.querySelector('#dialogbody pre').textContent")
        assert all(s in preview for s in ["2140", "rolled oats", "sesame"])
        assert "Private stock" not in preview and "Family lunch" not in preview
        sent.assert_not_called()
        # A list that ends early explains the limit and returns to the request.
        complete = sent.return_value
        sent.return_value = {"text": complete["text"][:60], "truncated": True}
        text("Send once")
        wait(
            "document.querySelector('#dialog-status').textContent.includes('cut off at the length limit')"
        )
        title("Plan with AI")
        sent.return_value = complete
        sent.reset_mock()
        click("#draft-go")
        title("Send to cloud?")
        assert js("document.querySelector('#dialogbody pre').textContent") == preview
        text("Send once")
        title("Review suggested meals")
        sent.assert_called_once()
        payload = sent.call_args.args[0]
        assert payload["prompt"] == preview and payload["model"] == "gpt-example"
        assert payload["options"] == {"effort": "high"}
        assert js("document.querySelector('#dialogactions .primary').disabled")
        assert not js("document.querySelector('[name=weeklySelected]').checked")
        click(".week-fields summary")
        write("[name=weeklyName]", "Fresh fruit")
        write(".week-fields textarea", "1 apple")
        click("[name=weeklySelected]")
        text("Review additions")
        title("Confirm meal plan")
        assert ui.app.planner.snapshot() == baseline
        click("#close")
        closed()
        assert ui.app.planner.snapshot() == baseline
        text("Plan with AI")
        assert not js("document.querySelector('[name=shareMealPrefs]').checked")
        click("#close")
    # The weekly route uses the reviewed local model workflow with the meal
    # grammar. Cancelling the review must leave the planner unchanged.
    local = dict(
        id="c" * 64, file="Menu.gguf", repo="Example", size=64 << 20, kind="chat", category="gguf"
    )
    proposal = {**suggestion, "name": "Fruit cup", "ingredients": ["1 apple", "1 banana"]}
    with (
        patch.object(ui.app.hub, "inventory", return_value=[local]),
        patch.object(ui.app.hub, "_installed", return_value=(SimpleNamespace(**local), None)),
        patch.object(ui.app.hub, "catalog", return_value=[]),
        patch.object(ui.app.hub, "hardware", return_value={"llama_server": True}),
        patch.object(models, "_memory", return_value=(8 << 30, 4 << 30)),
        patch.object(models, "ModelHub") as worker,
        patch.object(
            generation, "_local_chat", return_value={"text": json.dumps({"items": [proposal] * 7})}
        ) as draft,
    ):
        text("Build week")
        click(".meal-slot-options input[value=snack]")
        text("Use AI")
        wait("document.querySelector('#draft-model')?.textContent.includes('Menu.gguf')", 15)
        click("#draft-go")
        title("Run local models?")
        draft.assert_not_called()
        text("Run locally")
        title("Review suggested meals")
        assert js("document.querySelectorAll('.week-card').length===7")
        assert draft.call_args.kwargs["structured"] == "meal"
        prompt = draft.call_args.args[2]
        assert prompt.count("Do not use emojis.") == 1 and prompt.count("snack") == 7
        assert "sesame" not in prompt and "Private stock" not in prompt
        worker.return_value.stop.assert_called_once()
        click("#close")
        assert ui.app.planner.snapshot() == baseline
    print(
        "Meal week, preferences, pantry, calendar log, shared model review and exact undo passed."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    with (
        desktop_case(capture_dir=args.capture) as ui,
        patch.object(
            Call, "send", side_effect=AssertionError("Unexpected network request")
        ) as external,
    ):
        exercise(ui)
        external.assert_not_called()


if __name__ == "__main__":
    main()
