"""Run with python -m tests.meals_smoke. Uses the packaged UI and a temporary planner."""

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from tests.desktop_case import desktop_case


def keep_logged_amounts(ui):
    """Half a 400 kcal meal stays a 200 kcal log after its recipe and plan change."""
    day = date.today()
    entry = {"name": "Rice bowl", "slot": "lunch", "kcal": 400, "protein": 20, "carbs": 50}
    entry |= {"fat": 10, "servings": 1, "ingredients": "", "instructions": "", "source": ""}
    ui.app.planner.clear()
    recipe, _ = ui.app.planner.save(
        [{**entry, "kind": "recipe"}, {**entry, "kind": "meal", "day": day.isoformat()}]
    )

    def food():
        [record] = [e for e in ui.app.planner.snapshot()["entries"] if e["kind"] == "food"]
        return record

    def submit():
        ui.click("#dialogactions .primary")
        ui.wait('!document.querySelector("#dialog").open')

    def reopen():
        ui.click(".meal-log.logged")
        ui.wait('document.querySelector(".meal-log-preview")')

    def preview(text):
        ui.wait(
            f'document.querySelector(".meal-log-preview").innerText.startsWith({json.dumps(text)})'
        )

    def use_plan():
        ui.click('#dialogbody input[type="checkbox"]')

    ui.click('#rail [data-screen="today"]')
    ui.click('#rail [data-screen="meals"]')
    ui.wait('document.querySelector(".meal-entry .meal-log")')
    ui.click(".meal-entry .meal-log")
    ui.write('#dialogbody input[type="number"]', "0.5")
    submit()
    original = food()
    assert original["kcal"] == 200 and original["serving"] == "0.5 servings"

    ui.by_text("Recipes")
    ui.by_text("View recipe")
    ui.by_text("Edit recipe")
    ui.write(".meal-nutrients input", "500")
    submit()
    saved = {e["id"]: e for e in ui.app.planner.snapshot()["entries"]}
    assert saved[recipe["id"]]["kcal"] == 500 and food() == original
    ui.by_text("Week")
    reopen()
    preview("200 kcal")
    assert not ui.js("document.querySelector('#dialogbody input[type=\"checkbox\"]')")
    ui.click("#close")

    ui.click(".meal-detail")
    ui.by_text("Edit or move")
    ui.write(".meal-nutrients input", "500")
    submit()
    assert food() == original

    # Correcting only the date keeps the amounts that were logged.
    reopen()
    preview("200 kcal")
    ui.capture("meal-log-kept")
    ui.write('#dialogbody input[type="date"]', (day - timedelta(days=1)).isoformat())
    submit()
    original["day"] = (day - timedelta(days=1)).isoformat()
    assert food() == original
    reopen()
    ui.write('#dialogbody input[type="number"]', "1")
    preview("400 kcal")
    use_plan()
    preview("500 kcal")
    use_plan()
    ui.write('#dialogbody input[type="number"]', "0.5")
    preview("200 kcal")
    use_plan()
    preview("250 kcal")
    submit()
    assert food()["kcal"] == 250

    # A corrected portion in words has no serving count. Keep it as written.
    [custom] = ui.app.planner.save([{**food(), "serving": "Small bowl", "kcal": 180}])
    ui.click('#rail [data-screen="today"]')
    ui.click('#rail [data-screen="meals"]')
    reopen()
    preview("180 kcal")
    assert ui.js("document.querySelector('#dialogbody input[type=\"number\"]').disabled")
    ui.write('#dialogbody input[type="date"]', day.isoformat())
    submit()
    assert food() == {**custom, "day": day.isoformat()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    with desktop_case(capture_dir=args.capture) as ui:
        js, wait, click, write = ui.js, ui.wait, ui.click, ui.write

        def choose(selector, value):
            js(
                f"{{const el=document.querySelector({json.dumps(selector)});"
                f'el.value={json.dumps(value)};el.dispatchEvent(new Event("change"))}}'
            )

        def submit():
            click("#dialogactions .primary")
            wait('!document.querySelector("#dialog").open')

        def capture(name):
            if args.capture:
                wait('document.getElementById("toast").hidden', seconds=7)
                ui.capture(name)

        click('#rail [data-screen="meals"]')
        wait("document.querySelectorAll('#meals .meal-day').length===7")
        assert js("document.querySelectorAll('.meal-slot').length") == 4
        day = date.fromisoformat(js('document.querySelector(".meal-week-bar input").value'))
        start = day - timedelta(days=day.weekday())
        end = start + timedelta(days=6)
        other = end if start == day else start

        def records(kind):
            data = ui.app.planner.read(start.isoformat(), end.isoformat())
            return [entry for entry in data["entries"] if entry["kind"] == kind]

        ui.check_size()
        assert not records("meal") and not records("food")
        ui.by_text("Add meal")
        write(".meal-editor textarea", "40 g oats\n1 apple")
        ui.by_text("Estimate locally")
        wait('document.querySelector(".meal-estimate-preview button")')
        assert js('document.querySelector(".meal-nutrients input").value') == "0"
        ui.by_text("Use estimate")
        assert js('document.querySelector(".meal-nutrients input").valueAsNumber') > 0
        assert "USDA FDC" in js(
            'document.querySelector(".meal-editor input[maxlength=\\"512\\"]").value'
        )
        click("#close")
        assert not records("meal") and not records("food")
        click('button[aria-label="Add breakfast"]')
        write('.meal-editor input[type="text"]', "Maple oat bowl")
        write('.meal-when input[type="number"]', "2")
        for index, value in enumerate(("300", "9.5", "54", "5"), 1):
            write(f".meal-nutrients label:nth-child({index}) input", value)
        write(
            ".meal-editor textarea",
            "1/2 cup oats\n20g cocoa\n1 tsp honey\nSalt to taste\n1 1/2 tbsp seeds\n2% milk",
        )
        write(
            '.meal-editor textarea[maxlength="8000"]',
            "Mix <b>the oats</b> with the remaining ingredients.",
        )
        click('.meal-editor input[type="checkbox"]')
        submit()
        wait('document.querySelector(".meal-energy strong")?.textContent==="600"')
        assert js("document.querySelector('.meal-macro strong').textContent") == "19 g"
        [meal] = records("meal")
        [recipe] = records("recipe")
        assert "day" not in recipe
        assert meal["day"] == day.isoformat() and meal["slot"] == "breakfast"
        assert not records("food")
        click(".meal-log")
        click("#close")
        assert not records("food")
        click(".meal-log")
        write('#dialogbody input[type="number"]', "1.5")
        wait('document.querySelector(".meal-log-preview").innerText.includes("450 kcal")')
        submit()
        wait("document.querySelector('.meal-log.logged')")
        [food] = records("food")
        assert food["kcal"] == 450 and food["note"] == "Planned meal " + meal["id"]
        click(".meal-log")
        write('#dialogbody input[type="number"]', "1")
        submit()
        [updated] = records("food")
        assert updated["kcal"] == 300 and updated["id"] == food["id"]
        assert records("meal") == [meal]

        click(".meal-detail")
        assert not js('document.querySelector("#dialogbody b")')
        assert js('document.querySelector("#dialogbody").innerText.includes("<b>the oats</b>")')
        ui.by_text("Repeat")
        ui.by_text("Select all")
        submit()
        assert len(records("meal")) == 7 and len(records("food")) == 1
        capture("meals")
        ui.by_text("Overview")
        wait("document.querySelectorAll('button.meal-line').length===7")
        ui.check_size()
        ui.window.resize(720, 580)
        wait("window.innerWidth<=720")
        ui.check_size()
        ui.by_text("Day view")
        click(".meal-detail")
        ui.by_text("Repeat")
        ui.by_text("Select all")
        assert js("document.querySelector('#dialogactions .primary').disabled")
        click("#close")

        ui.by_text("Grocery list")
        wait("document.querySelectorAll('.meal-grocery').length===6")
        labels = json.loads(
            js(
                "JSON.stringify([...document.querySelectorAll('.meal-grocery span')].map(x=>x.textContent))"
            )
        )
        assert labels == [
            "7 cup oats",
            "280 g cocoa",
            "14 tsp honey",
            "Salt to taste × 14 servings",
            "21 tbsp seeds",
            "2% milk × 14 servings",
        ], labels
        ui.check_size()
        click(".meal-grocery input")
        wait('document.querySelector(".meal-list h3").textContent.includes("1 of")')
        [check] = records("grocery")
        assert check["day"] == start.isoformat() and check["name"] == labels[0]
        ui.by_text("Recipes")
        ui.check_size()
        ui.by_text("Grocery list")
        assert js('document.querySelector(".meal-grocery input").checked')
        ui.by_text("Clear checks")
        submit()
        wait('document.querySelector(".meal-list h3").textContent.includes("0 of")')
        assert not records("grocery")

        ui.by_text("Week")
        ui.window.resize(1380, 900)
        click(".meal-detail")
        ui.by_text("Edit or move")
        write(".meal-when input[type=date]", other.isoformat())
        choose(".meal-when select", "dinner")
        submit()
        moved = next(e for e in records("meal") if e["id"] == meal["id"])
        assert moved["day"] == other.isoformat() and moved["slot"] == "dinner"
        click(f".meal-day:nth-child({other.weekday() + 1})")
        wait("document.querySelector('.meal-log.logged')")
        click(".meal-entry:has(.logged) .meal-detail")
        click('[aria-label="Remove meal"]')
        click("#dialogactions .danger")
        wait('document.querySelectorAll(".meal-entry").length===1')
        assert len(records("meal")) == 6 and records("food") == [updated]

        ui.by_text("Recipes")
        write(".meal-search input", "maple")
        assert js('document.querySelectorAll(".meal-recipe").length') == 1
        ui.by_text("View recipe")
        ui.by_text("Edit recipe")
        write('.meal-editor input[type="text"]', "Cocoa oat bowl")
        submit()
        [renamed] = records("recipe")
        assert renamed["name"] == "Cocoa oat bowl"
        assert all(e["name"] == meal["name"] for e in records("meal"))
        click(".meal-recipe .secondary")
        submit()
        assert len(records("meal")) == 7
        assert not ui.app.dispatch("state", {})["cloud"]
        ui.check_size()
        keep_logged_amounts(ui)
        print("Meal planner passed with a temporary local profile.")


if __name__ == "__main__":
    main()
