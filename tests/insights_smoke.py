"""Exercise the Full edition in a throwaway profile with synthetic test records."""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from tests.desktop_case import desktop_case

WORKOUT = "date,name,type,minutes,distance,distance_unit\r\n"
RECOVERY = "date,sleep_minutes,resting_hr_bpm,hrv_ms,energy,stress\n"
ROWS = WORKOUT + (
    '2024-02-29,"Track ""A"", morning",cardio,60,10,km\r\n'
    "2024-03-01,Easy run,cardio,30,1,mi\r\n"
    "2024-03-01,Strength,strength,45,,\r\n"
    "2024-03-01,EASY   RUN,cardio,30,1.609344,km\r\n"
)
READINGS = RECOVERY + (
    "2024-12-31,441,60,46,3,2\n"
    "2024-12-29,390,65,,4,2\n"
    "2024-12-30,,61,,4,1\n"
    "2024-12-29,400,60,52,4,1\n"
)
DIALOG_OPEN = 'document.querySelector("#dialog").open'


def records(ui, kind):
    result = ui.app.dispatch(
        "planner", {"start": "2024-01-01", "end": "2024-12-31", "anchor": "2024-12-31"}
    )
    return [item for item in result["entries"] if item["kind"] == kind]


def pick(ui, kind, csv):
    """Simulate a user-chosen File without touching a permanent file or an account."""
    picker = f"#insights-file-{kind}"
    ui.wait(
        f'document.querySelector("{picker}") && !document.querySelector("{picker}").parentElement.querySelector("button.secondary").disabled'
    )
    content = (
        json.dumps(csv) if isinstance(csv, str) else "new Uint8Array(" + json.dumps(list(csv)) + ")"
    )
    ui.js(f"""{{
        document.querySelector('#toast').hidden=true;
        const picker=document.querySelector("{picker}");
        const selected=new DataTransfer();
        selected.items.add(new File([{content}], "export.csv", {{type:"text/csv"}}));
        picker.files=selected.files;
        picker.dispatchEvent(new Event("change"));
    }}""")


def checkin(ui):
    ui.by_text("Recovery")
    ui.wait('document.querySelector(".iv-measures")')
    assert ui.js('document.querySelectorAll(".iv-trend").length') == 0
    ui.js("""{
        const date=document.querySelector('#insights input[type=date]');
        date.value="2024-12-31";
        date.dispatchEvent(new Event('change'));
    }""")
    ui.wait('document.querySelector(".iv-welcome h3")?.innerText==="Dec 31, 2024"')
    ui.by_text("Add check-in")
    ui.click("#dialogactions .primary")
    ui.wait('document.querySelector("#dialog-status").innerText.includes("least one")')
    ui.write('[name="sleepHours"]', "24")
    ui.write('[name="sleepMinutes"]', "30")
    ui.click("#dialogactions .primary")
    ui.wait('document.querySelector("#dialog-status").innerText.includes("24 hours")')
    ui.write('[name="sleepHours"]', "7")
    ui.write('[name="restingHeartRate"]', "62")
    ui.write('[name="heartRateVariability"]', "49")
    ui.click('[aria-label^="Energy 4"]')
    ui.click('[aria-label^="Stress 2"]')
    assert ui.js('document.querySelector("#dialog-status").hidden')
    ui.write("#dialogbody textarea", "Morning walk in the park.")
    ui.capture("insights-checkin")
    ui.write("#dialogbody textarea", "Text only <em>inert</em>")
    ui.click("#dialogactions .primary")
    ui.wait("!" + DIALOG_OPEN)
    ui.wait('document.querySelectorAll(".iv-trend circle").length===5')
    assert not ui.js('document.querySelector(".iv-welcome em")')
    (saved,) = records(ui, "recovery")
    assert [saved[k] for k in ("sleep", "hr", "hrv", "energy", "stress")] == [450, 62, 49, 4, 2]
    ui.by_text("Edit check-in")
    ui.write('[name="sleepHours"]', "8")
    ui.write('[name="heartRateVariability"]', "")
    ui.click('[aria-label^="Stress 2"]')
    ui.click("#dialogactions .primary")
    ui.wait("!" + DIALOG_OPEN)
    (edited,) = records(ui, "recovery")
    assert edited["id"] == saved["id"]
    assert (edited["sleep"], edited["hrv"], edited["stress"]) == (510, 0, 0)
    for confirm in [False, True]:
        ui.by_text("Edit check-in")
        ui.click("#dialogactions .danger")
        ui.wait('document.querySelector("#dialogtitle").innerText==="Delete check-in?"')
        ui.click("#dialogactions .danger" if confirm else "#dialogactions .secondary")
        ui.wait("!" + DIALOG_OPEN)
        if not confirm:
            assert records(ui, "recovery") == [edited]
    ui.wait('!document.querySelector("button.iv-checkin-line")')
    assert not records(ui, "recovery")


def invalid_imports(ui):
    bad = [
        b"\xff\xfe",
        "x" * (128 * 1024 + 1),
        WORKOUT,
        WORKOUT + "2024-01-01,Run,cardio,30,1,km\n" * 65,
        WORKOUT.replace("name", "unknown") + "2024-01-01,Run,cardio,30,1,km",
        WORKOUT + '2024-01-01,"Run,cardio,30,1,km',
        WORKOUT + "2024-01-01,Run,run,30,1,km",
        WORKOUT + "2024-01-01,Run,cardio,30.5,1,km",
        WORKOUT + "2024-01-01,Run,cardio,30,-1,km",
        WORKOUT + "2024-01-01,Run,cardio,30,1,",
        WORKOUT + "2024-01-01,Run,cardio,30,1,m",
        WORKOUT + "2024-01-01,Run,cardio,30,1e3,km",
        WORKOUT + "2024-01-01,Run,cardio,30,10001,km",
        WORKOUT + "2024-01-01,Run,cardio,30,1,km,extra",
        WORKOUT + "2024-01-01,=1+1,cardio,30,1,km",
        WORKOUT + "2024-01-01,<b>markup</b>,cardio,30,1,km",
        WORKOUT + "2024-01-01,Run,cardio,30,1,km\n2024-02-31,Run,cardio,30,1,km",
        WORKOUT + "2022-01-01,Run,cardio,30,1,km\n2024-02-01,Run,cardio,30,1,km",
    ]
    for text in bad + [
        RECOVERY + "2024-02-29,0,0,0,0,0",
        RECOVERY + "2024-02-29,420,50,55,6,0",
        RECOVERY + "2024-02-29,420,-1,55,5,0",
        RECOVERY + "9998-02-03,400,60,55,5,1",
        RECOVERY + "2024-02-29,1441,0,0,0,1",
    ]:
        pick(
            ui,
            "recovery" if isinstance(text, str) and text.startswith(RECOVERY) else "workout",
            text,
        )
        ui.wait('!document.querySelector("#toast").hidden')
        assert not ui.js(DIALOG_OPEN)
    assert not records(ui, "workout") and not records(ui, "recovery")


def import_workouts(ui):
    ui.by_text("Sources")
    ui.capture("insights-sources")
    invalid_imports(ui)
    pick(
        ui, "workout", WORKOUT + "".join(f"2024-01-01,Run {i},cardio,30,1,km\n" for i in range(64))
    )
    ui.wait(DIALOG_OPEN)
    assert ui.js('document.querySelectorAll(".iv-preview-row input:checked").length') == 64
    ui.click("#dialogactions .secondary")
    ui.wait("!" + DIALOG_OPEN)
    for save in [False, True]:
        pick(ui, "workout", "\ufeff" + ROWS)
        ui.wait(DIALOG_OPEN)
        assert ui.js('document.querySelectorAll(".iv-preview-row input:checked").length') == 3
        assert ui.js('document.querySelectorAll(".iv-preview-row input:disabled").length') == 1
        assert not records(ui, "workout")
        if not save:
            ui.click(".iv-preview-row input")
            ui.wait(
                'document.querySelector("#dialogactions .primary").innerText.includes("2 workouts")'
            )
            ui.capture("insights-review")
            ui.click("#dialogactions .secondary")
        else:
            ui.click("#dialogactions .primary")
        ui.wait("!" + DIALOG_OPEN)
    ui.wait('document.querySelectorAll("button.iv-cell").length===366')
    saved = records(ui, "workout")
    assert len(saved) == 3 and saved[0]["name"] == 'Track "A", morning'
    assert all(w["done"] for w in saved)
    stats = json.loads(
        ui.js(
            'JSON.stringify([...document.querySelectorAll(".iv-stat-value")].map(e=>e.textContent))'
        )
    )
    assert stats == ["3", "2", "2h 15m", "11.61 km"], stats
    ui.click(".iv-switch-distance")
    ui.wait('document.querySelector(".iv-stats").innerText.includes("7.21 mi")')
    assert ui.js('document.activeElement.matches(".iv-switch-distance")')
    ui.click(".iv-switch-distance")
    assert ui.js('document.querySelectorAll(".iv-month").length') == 12
    assert ui.js('document.querySelector(".iv-highlights").innerText.includes("2 days")')
    ui.click('.iv-month[data-month="2"]')
    assert ui.js("document.activeElement.dataset.month") == "2"
    assert ui.js('document.querySelectorAll(".iv-session").length') == 1
    ui.by_text("All months")
    assert ui.js('document.querySelectorAll(".iv-session").length') == 3
    ui.js("""{
      const first=document.querySelector('.iv-cell[data-day="2024-02-29"]');
      first.focus();first.dispatchEvent(new KeyboardEvent("keydown",{key:"ArrowDown"}));
    }""")
    assert ui.js("document.activeElement.dataset.day") == "2024-03-01"
    ui.click('.iv-cell[data-day="2024-02-29"]')
    ui.wait('document.querySelector("#workouts input[type=date]")?.value==="2024-02-29"')
    ui.by_text("Year view")
    ui.wait('document.querySelectorAll("button.iv-cell").length===366')
    ui.click('button[aria-label="Previous year"]')
    ui.wait('document.querySelectorAll("button.iv-cell").length===365')
    assert not ui.js('document.querySelector(".iv-session")')
    ui.click('button[aria-label="Next year"]')
    ui.wait('document.querySelectorAll("button.iv-cell").length===366')
    ui.by_text("Sources")
    pick(ui, "workout", ROWS)
    ui.wait(DIALOG_OPEN)
    assert ui.js('document.querySelector("#dialogactions .primary").disabled')
    ui.click("#dialogactions .secondary")
    assert records(ui, "workout") == saved

    # A renamed workout is a possible match. It is only imported again on request.
    ui.app.planner.save([{**saved[0], "name": "Club night"}])
    renamed = records(ui, "workout")
    pick(ui, "workout", ROWS)
    ui.wait(DIALOG_OPEN)
    assert ui.js('document.querySelector("#dialogactions .primary").disabled')
    assert ui.js('document.querySelectorAll(".iv-preview-row input:not(:disabled)").length') == 1
    assert ui.js('document.querySelector(".iv-preview").innerText.includes("Club night")')
    ui.capture("insights-possible-match")
    ui.click(".iv-preview-row input:not(:disabled)")
    ui.wait('!document.querySelector("#dialogactions .primary").disabled')
    ui.click("#dialogactions .secondary")
    assert records(ui, "workout") == renamed
    ui.app.planner.save([saved[0]])


def import_readings(ui):
    pick(ui, "recovery", READINGS)
    ui.wait(DIALOG_OPEN)
    assert ui.js('document.querySelectorAll(".iv-preview-row input:checked").length') == 3
    ui.click("#dialogactions .primary")
    ui.wait("!" + DIALOG_OPEN)
    ui.wait('document.querySelectorAll("button.iv-checkin-line").length===3')
    assert len(records(ui, "recovery")) == 3
    path = ui.js('document.querySelector(".iv-measure .iv-trend path").getAttribute("d")')
    assert path.count("M") == 2 and "L" not in path, path
    assert ui.js('document.querySelector(".iv-stat-value").innerText') == "7h 21m"
    ui.by_text("Sources")
    pick(ui, "recovery", READINGS)
    ui.wait(DIALOG_OPEN)
    assert ui.js('document.querySelector("#dialogactions .primary").disabled')
    ui.click("#dialogactions .secondary")


def training_day(day, kind, minutes, distance, done=True):
    return {
        "kind": "workout",
        "day": day,
        "name": kind.capitalize() + " session",
        "type": kind,
        "minutes": minutes,
        "sets": 0,
        "reps": 0,
        "weight": 0,
        "weightUnit": "kg",
        "distance": distance,
        "distanceUnit": "km",
        "note": "",
        "done": done,
    }


def populate(ui):
    # Synthetic fixtures used only in this temporary test database. A date in a
    # leap year exercises all 366 cells and the end of December.
    from PySide6.QtTest import QTest

    fixtures = []
    for i in range(366):
        day = (date(2024, 1, 1) + timedelta(days=i)).isoformat()
        if (i * 37 + i * i) % 23 in (1, 5, 8, 12, 15, 19, 20) or i % 7 == 3:
            continue
        kind = ("cardio", "strength", "mobility", "cardio", "sport", "strength", "other")[i % 7]
        fixtures.append(
            training_day(
                day, kind, 15 + (i * 53 + i * i) % 115, 3 + i % 14 if kind == "cardio" else 0
            )
        )
    for i in range(3, 30):
        day = (date(2024, 12, 31) - timedelta(days=i)).isoformat()
        fixtures.append(
            {
                "kind": "recovery",
                "day": day,
                "sleep": 365 + (i * 67) % 141,
                "hr": 52 + i % 11,
                "hrv": 40 + (i * 19) % 31,
                "energy": 2 + (i * 5) % 4,
                "stress": 1 + (i * 7) % 4,
                "note": "",
            }
        )
    fixtures.append(training_day("2024-12-31", "other", 1440, 9000, False))
    for start in range(0, len(fixtures), 64):
        ui.app.dispatch("planner-save", {"entries": fixtures[start : start + 64]})
    ui.click('#rail [data-screen="today"]')
    ui.wait('document.querySelector(".today-mast")')
    ui.click('#rail [data-screen="insights"]')
    ui.by_text("Recovery")
    # Re-select the end of the fixture year after navigation to Today.
    ui.js("""{
        const date=document.querySelector('#insights input[type=date]');
        date.value="2024-12-31"; date.dispatchEvent(new Event('change'));
    }""")
    ui.wait('document.querySelectorAll("button.iv-checkin-line").length===14')
    ui.capture("insights-recovery")
    ui.by_text("7 days")
    assert ui.js('document.querySelectorAll("button.iv-checkin-line").length') == 7
    ui.by_text("30 days")
    assert ui.js('document.querySelectorAll("button.iv-checkin-line").length') == 30
    ui.by_text("Activity")
    ui.wait('document.querySelectorAll("button.iv-cell").length===366')
    num = sum(w["done"] for w in records(ui, "workout"))
    assert ui.js('document.querySelector(".iv-stat-value").innerText') == str(num)
    assert ui.js('document.querySelectorAll(".iv-session").length') == 8
    assert ui.js('document.querySelectorAll(".iv-filled").length') == 12
    ui.capture("insights-activity")
    ui.by_text("Show more")
    assert ui.js('document.querySelectorAll(".iv-session").length') == 16
    ui.check_size()
    ui.click("#rail [data-appearance]")
    ui.click('.mode-tile[data-mode="light"]')
    ui.click("#look-save")
    ui.wait('!document.querySelector("#look-save").offsetWidth')
    ui.wait('document.querySelector("#toast").hidden', seconds=7)
    ui.capture("insights-light")
    for width, height in [(920, 730), (720, 580)]:
        ui.window.resize(width, height)
        QTest.qWait(130)
        for tab in ("Recovery", "Activity", "Sources"):
            ui.by_text(tab)
            if tab == "Activity":
                ui.wait('document.querySelector(".iv-grid")')
            ui.check_size()
            if width == 720:
                ui.capture("insights-small-" + tab.lower())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    with desktop_case(capture_dir=args.capture) as ui:
        if args.capture:
            from PySide6.QtTest import QTest

            original = ui.capture

            def capture(name):
                # Allow the offscreen software renderer to finish transitions.
                QTest.qWait(800)
                original(name)

            ui.capture = capture
        ui.click('#rail [data-screen="insights"]')
        ui.wait('document.querySelector(".iv-grid")')
        assert ui.js('document.querySelectorAll(".iv-session").length') == 0
        ui.capture("insights-empty")
        checkin(ui)
        import_workouts(ui)
        import_readings(ui)
        populate(ui)
        assert ui.app.dispatch("state", {})["cloud"] is False
    print("Insights desktop checks passed.")


if __name__ == "__main__":
    main()
