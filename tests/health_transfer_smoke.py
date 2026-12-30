"""Review made-up phone records inside an isolated, temporary Full desktop."""

import base64
import json
import sys
from pathlib import Path
from threading import Event
from unittest.mock import patch

from tests.desktop_case import desktop_case
from tests.test_health_transfer import CHECK, DAY, RUN, open_packet, packet

WALK = "2024-03-01,Walk,cardio,20,,"
SPRINT = "2024-02-29,Sprints,cardio,30,2,km"
FOLLOWUP = CHECK.replace(DAY, "2024-03-02")


def show_sources(ui):
    ui.click("#rail [data-screen=insights]")
    ui.by_text("Sources")
    ui.wait("document.querySelector('#health-packet')")


def choose(ui, value, name="export.aetherhealth", *, after_key=False):
    picker = "health-key-file" if after_key else "health-packet"
    ui.wait(f"document.getElementById('{picker}')")
    ui.js(f"""{{
      const selected = new DataTransfer();
      const picker = document.getElementById('{picker}');
      const file = new File([new Uint8Array({json.dumps(list(base64.b64decode(value["packet"])))})],
        {json.dumps(name)}, {{type: "application/octet-stream"}});
      selected.items.add(file);
      picker.files = selected.files;
      picker.dispatchEvent(new Event('change'));
    }}""")
    assert ui.js(f"document.getElementById('{picker}').files.length===0")


def includes(ui, selector, text):
    ui.wait(
        "document.querySelector("
        + json.dumps(selector)
        + ")?.textContent.includes("
        + json.dumps(text)
        + ")"
    )


def enter(ui, value):
    ui.wait("document.querySelector('#dialog[open] #health-key')")
    assert ui.js("document.querySelector('#health-key').type==='password'")
    ui.write("#health-key", value["key"])
    ui.click("#dialogactions .primary")
    ui.wait("!document.querySelector('#health-key')?.value")


def closed(ui):
    ui.wait("!document.querySelector('#dialog').open")


def set_choice(ui, i, option):
    selector = f'.health-record[data-row="{i}"] select'
    ui.wait(f"document.querySelector({json.dumps(selector)})")
    ui.js(
        "{const picker=document.querySelector("
        + json.dumps(selector)
        + "); picker.value="
        + json.dumps(option)
        + ";picker.dispatchEvent(new Event('change'));}"
    )
    assert ui.js(f"document.querySelector({json.dumps(selector)}).value") == option


def seed(ui):
    _, entries = open_packet(packet([RUN, SPRINT]))
    entries[0].update(done=False, minutes=45, note="Private training note", sets=3)
    entries.append(
        dict(
            kind="recovery",
            day=DAY,
            sleep=450,
            hr=61,
            hrv=0,
            energy=2,
            stress=0,
            note="Private sleep note",
        )
    )
    ui.app.planner.save(entries)


def key_first(ui):
    """The originating phone may clear its key when switching apps to move the file."""
    initial = ui.app.planner.snapshot()
    value = packet(recovery=[CHECK], source="android")
    ui.by_text("Enter key first")
    ui.wait("document.querySelector('#dialog[open] #health-key')")
    assert ui.js("document.activeElement.id==='health-key'")
    ui.check_size()
    ui.write("#health-key", value["key"][:-1])
    assert ui.js("document.querySelector('.health-file button').disabled")
    ui.write("#health-key", value["key"][:-1] + "B")
    includes(ui, "#dialogbody", "Check the last character")
    assert ui.js("document.querySelector('.health-file button').disabled")
    ui.write("#health-key", value["key"])
    assert ui.js("!document.querySelector('.health-file button').disabled")
    assert ui.js("document.querySelector('#dialogactions .primary').disabled")
    ui.by_text("Show key")
    assert ui.js("document.querySelector('#health-key').type==='text'")
    ui.js("window.dispatchEvent(new Event('blur'))")
    assert ui.js("document.querySelector('#health-key').type==='password'")
    choose(ui, value, "wrong.csv", after_key=True)
    includes(ui, "#dialogbody", "Choose one encrypted")
    assert ui.js("document.querySelector('#dialogactions .primary').disabled")
    choose(ui, value, after_key=True)
    includes(ui, ".health-file", "export.aetherhealth")
    # Hold a test-only reference so the assertion also checks the detached input.
    ui.js("window.previousKey=document.querySelector('#health-key'); void 0")
    ui.click("#dialogactions .primary")
    includes(ui, "#dialogtitle", "Review phone records")
    assert ui.js("previousKey.value==='' && !previousKey.isConnected")
    includes(ui, "#dialogbody", "Android sleep uses the date the session started")
    ui.click("#close")
    closed(ui)

    # Test clear on dismissal, and expiry across suspend or a slow system picker.
    for finish in ("cancel", "resume"):
        ui.by_text("Enter key first")
        ui.wait("document.querySelector('#dialog[open] #health-key')")
        ui.write("#health-key", value["key"])
        ui.js("window.previousKey=document.querySelector('#health-key'); void 0")
        if finish == "cancel":
            ui.click("#close")
        else:
            ui.js("""{
              const now = Date.now;
              try {
                Date.now = () => now() + 301000;
                window.dispatchEvent(new Event('focus'));
              } finally {
                Date.now = now;
              }
            }""")
        closed(ui)
        ui.wait("previousKey.value===''")
    ui.js("delete window.previousKey")
    assert ui.app.planner.snapshot() == initial


def cancel_tests(ui, value):
    initial = ui.app.planner.snapshot()
    choose(ui, value, "other.csv")
    includes(ui, "#toast", "encrypted")
    closed(ui)
    choose(ui, value)
    enter(ui, packet([RUN]))
    includes(ui, "#dialogbody", "Could not open")
    assert not ui.js("document.querySelector('#health-key').value")
    enter(ui, value)
    includes(ui, "#dialogtitle", "Review phone records")
    assert not ui.js("!!document.querySelector('#health-key')")
    assert "Private" not in ui.js("document.querySelector('#dialogbody').textContent")
    ui.by_text("Select new")
    ui.by_text("Review selected")
    includes(ui, "#dialogtitle", "Confirm phone import")
    ui.click("#close")
    closed(ui)
    assert ui.app.planner.snapshot() == initial


def late_preview(ui, value):
    dispatch = ui.app.dispatch
    started, release, discarded = Event(), Event(), Event()

    def delay(action, fields):
        answer = dispatch(action, fields)
        if action == "planner-health-preview":
            started.set()
            if not release.wait(15):
                raise AssertionError("Timed out waiting for cancellation")
        if action == "planner-health-discard":
            discarded.set()
        return answer

    with patch.object(ui.app, "dispatch", side_effect=delay):
        choose(ui, value)
        enter(ui, value)
        ui.wait_event(started)
        ui.click("#rail [data-screen=today]")
        ui.wait("document.querySelector('#day-entry')")
        release.set()
        ui.wait_event(discarded)
        closed(ui)
        assert ui.app.planner._health_review is None
    show_sources(ui)


def overlapping_previews(ui):
    """A canceled worker reaching the planner late cannot replace a newer review."""
    first, second = packet([RUN]), packet(recovery=[FOLLOWUP], source="android")
    dispatch = ui.app.dispatch
    started, release, discarded = Event(), Event(), Event()
    second_review = []

    def delay(action, fields):
        if action == "planner-health-preview" and fields["packet"] == first["packet"]:
            started.set()
            assert release.wait(15)
        answer = dispatch(action, fields)
        if action == "planner-health-preview" and fields["packet"] == second["packet"]:
            second_review.append(answer["review"])
        if action == "planner-health-discard":
            discarded.set()
        return answer

    with patch.object(ui.app, "dispatch", side_effect=delay):
        try:
            choose(ui, first)
            enter(ui, first)
            ui.wait_event(started)
            ui.click("#close")
            closed(ui)
            choose(ui, second)
            ui.write("#health-key", second["key"])
            ui.click("#dialogactions .primary")
            includes(ui, "#dialogbody", "Opening locally")
            # Finish a renderer round trip while the first desktop request is held.
            ui.js("document.querySelector('#health-key').disabled")
            assert not second_review
        finally:
            release.set()
        includes(ui, "#dialogbody", "Android sleep uses the date the session started")
        ui.wait_event(discarded)
        assert ui.app.planner._health_review.token == second_review[0]
        ui.click("#close")
        closed(ui)


def import_file(ui, value):
    before = ui.app.planner.snapshot()
    choose(ui, value)
    ui.wait("document.querySelector('#health-key')")
    ui.capture("transfer-key")
    enter(ui, value)
    ui.wait("document.querySelectorAll('.health-record').length===7")
    includes(ui, "#dialogbody", "iPhone sleep is split at local midnight")
    states = ui.js(
        "[...document.querySelectorAll('.health-record')].map(x=>x.dataset.state).join('|')"
    )
    assert states == "conflict|repeat|new|matched|conflict|conflict|new", states
    assert ui.js("document.querySelector('#dialogactions .primary').disabled")
    ui.by_text("Select new")
    includes(ui, "#dialogactions", "2 new")
    set_choice(ui, 0, "update-0")
    set_choice(ui, 4, "fill")
    set_choice(ui, 5, "use")
    includes(ui, "#dialogactions", "one recovery")
    assert ui.js("document.querySelector('#dialogactions .primary').disabled")
    set_choice(ui, 5, "skip")
    ui.capture("transfer-review")
    ui.by_text("Review selected")
    ui.wait("document.querySelectorAll('.health-record:not([hidden])').length===4")
    includes(ui, "#dialogactions", "2 updates")
    includes(ui, ".health-record[data-row='4']", "Fill missing")
    ui.by_text("Back")
    ui.wait("!document.querySelector('.health-toolbar').hidden")
    ui.window.resize(720, 620)
    ui.wait("innerWidth===720")
    ui.check_size()
    assert ui.js(
        "document.querySelector('#dialogbody').scrollWidth<=document.querySelector('#dialogbody').clientWidth+1"
    )
    ui.capture("transfer-compact")
    ui.by_text("Review selected")
    ui.capture("transfer-confirm")
    assert ui.app.planner.snapshot() == before
    ui.by_text("Import 4")
    closed(ui)
    ui.wait("document.querySelector('.iv-stage[data-view=recovery]')")
    entries = ui.app.planner.snapshot()["entries"]
    assert len(entries) == 5 and ui.app.planner._health_review is None
    run = next(item for item in entries if item.get("name") == "Run")
    assert (
        run["minutes"] == 22
        and run["done"]
        and run["sets"] == 3
        and run["note"] == "Private training note"
    )
    today = next(item for item in entries if item["day"] == DAY and item["kind"] == "recovery")
    assert (today["sleep"], today["hrv"], today["note"]) == (450, 35, "Private sleep note")
    assert ui.app.dispatch("request-monitor", {})["requests"] == []
    ui.window.resize(1380, 900)
    ui.wait("innerWidth===1380")


def stale(ui):
    ui.by_text("Sources")
    value = packet(["2024-03-02,Swim,cardio,30,,"])
    choose(ui, value)
    enter(ui, value)
    ui.by_text("Select new")
    ui.by_text("Review selected")
    _, entries = open_packet(value)
    ui.app.planner.save(entries)
    saved = ui.app.planner.snapshot()
    ui.by_text("Import 1")
    includes(ui, "#dialog-status", "changed")
    ui.click("#close")
    closed(ui)
    assert ui.app.planner.snapshot() == saved


def renamed(ui):
    value = packet(["2024-03-02,Swim,cardio,30,,"])
    swim = next(e for e in ui.app.planner.snapshot()["entries"] if e.get("name") == "Swim")
    ui.app.planner.save([{**swim, "name": "Pool laps"}])
    choose(ui, value)
    enter(ui, value)
    ui.wait("document.querySelector('.health-record')")
    includes(ui, ".health-record", "Pool laps")
    includes(ui, ".health-record", "Add it only if it was a separate session")
    assert ui.js("document.querySelector('.health-record').dataset.state") == "conflict"
    ui.capture("transfer-possible-match")
    ui.click("#close")
    closed(ui)


if __name__ == "__main__":
    with desktop_case(
        capture_dir=Path(sys.argv[1]) if len(sys.argv) > 1 else None, isolated=True
    ) as case:
        records = packet([RUN, RUN, WALK, SPRINT], [CHECK, CHECK.replace("465", "420"), FOLLOWUP])
        seed(case)
        show_sources(case)
        case.capture("transfer-sources")
        key_first(case)
        cancel_tests(case, records)
        late_preview(case, records)
        overlapping_previews(case)
        import_file(case, records)
        stale(case)
        renamed(case)
        print("Reviewed local phone transfer passed")
