"""Clear the paper journal while a second copy of Aether saves an entry. Prices are fictional."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from tests.desktop_case import desktop_case, hold_reply
from tests.test_paper import trade

DIALOG = "document.querySelector('#dialog').open"
ACCEPT = "document.querySelector('#dialogactions .danger')"
OTHER_COPY = """
import json, sys
from pathlib import Path
from aether.app import Workspace
root = Path(sys.argv[1])
app = Workspace(root / "other-models", data_root=root / "profile")
app.dispatch(sys.argv[2], json.loads(sys.argv[3]))
app.close()
"""


def other_window(ui, action, payload):
    subprocess.run(
        [sys.executable, "-c", OTHER_COPY, str(ui.root), action, json.dumps(payload)],
        cwd=Path(__file__).resolve().parent.parent,
        check=True,
        timeout=60,
    )


def notes(ui):
    return [e["note"] for e in ui.app.dispatch("paper", {})["entries"]]


def clear_after_another_window_saves(ui):
    js, click, wait = ui.js, ui.click, ui.wait
    ui.app.dispatch("paper-open", trade(note="From window A"))
    click('#sidebar [data-screen="market"]')
    click("#mk-explore")
    wait("document.querySelectorAll('.pp-row').length===1")

    click("#pp-clear")
    wait(DIALOG)
    ui.capture("paper-clear-review")
    # The new entry belongs to the group that window A is not showing.
    other_window(ui, "paper-open", trade(note="From window B", synthetic=False))
    # A double click approves only the entries in the first dialog.
    js("{const el=" + ACCEPT + ";el.click();el.click()}")
    wait("document.querySelector('#dialogtitle').textContent==='Clear the updated journal?'")
    assert js(ACCEPT + ".disabled")
    js(ACCEPT + ".click()")
    assert notes(ui) == ["From window B", "From window A"]
    text = js("document.querySelector('#dialogbody').innerText")
    assert "Nothing was cleared" in text and "2 entries" in text, text
    assert "Added: BTC · Long · 2 at $100.00 · Paper trade" in text, text
    # The refreshed list behind the dialog shows the new entry.
    assert js("document.querySelector('.pp-rows').textContent.includes('From window B')")
    ui.capture("paper-clear-again")

    # Cancel keeps both entries. A later clear starts from the refreshed list.
    ui.by_text("Cancel")
    wait("!" + DIALOG)
    assert notes(ui) == ["From window B", "From window A"]
    js("document.querySelector('#market-paper').scrollIntoView({block:'start'})")
    ui.capture("paper-clear-refreshed")
    click("#pp-clear")
    assert js("document.querySelector('#dialogtitle').textContent") == "Clear paper journal?"
    click("#dialogactions .danger")
    wait("!document.querySelector('.pp-row')")
    assert not notes(ui)


def fresh_confirmation_clears(ui):
    js, click, wait = ui.js, ui.click, ui.wait
    ui.app.dispatch("paper-open", trade(note="First"))
    reopen(ui)
    click("#pp-clear")
    other_window(ui, "paper-open", trade(note="Second"))
    click("#dialogactions .danger")
    wait("document.querySelector('#dialogtitle').textContent==='Clear the updated journal?'")
    assert len(notes(ui)) == 2
    click("#dialogactions .danger")
    wait("!document.querySelector('.pp-row')")
    assert not notes(ui) and not js(DIALOG)


def emptied_elsewhere(ui):
    ui.app.dispatch("paper-open", trade(note="Removed in B"))
    reopen(ui)
    ui.click("#pp-clear")
    entry = ui.app.dispatch("paper", {})["entries"][0]["id"]
    other_window(ui, "paper-delete", {"id": entry, "confirm": True})
    ui.click("#dialogactions .danger")
    ui.wait("!document.querySelector('.pp-row')")
    ui.wait("document.querySelector('#toast').textContent.includes('changed in another window')")
    assert not ui.js(DIALOG)


def interrupted_clear(ui):
    """Leaving Market or losing a reply never clears more or opens a late dialog."""
    js, click, wait = ui.js, ui.click, ui.wait
    ui.app.dispatch("paper-open", trade(note="Kept"))
    reopen(ui)
    click("#pp-clear")
    other_window(ui, "paper-open", trade(note="Also kept"))
    with hold_reply(ui, "paper-clear") as ready:
        click("#dialogactions .danger")
        ui.wait_event(ready)
        click('#sidebar [data-screen="chat"]')
    wait("document.querySelector('#toast').textContent.includes('changed in another window')")
    assert not js(DIALOG)
    click('#sidebar [data-screen="market"]')
    wait("document.querySelectorAll('.pp-row').length===2")
    assert not js(DIALOG)
    assert notes(ui) == ["Also kept", "Kept"]
    # The clear finishes, but its reply is lost. A repeat cannot remove a newer entry.
    click("#pp-clear")
    with hold_reply(ui, "paper-clear", fail=True) as ready:
        click("#dialogactions .danger")
        ui.wait_event(ready)
    wait("document.querySelector('#toast').textContent.includes('Delayed paper-clear failure')")
    assert not notes(ui)
    other_window(ui, "paper-open", trade(note="Newer"))
    click("#pp-clear")
    click("#dialogactions .danger")
    wait("document.querySelector('#dialogtitle').textContent==='Clear the updated journal?'")
    assert "Removed: 2 entries" in js("document.querySelector('#dialogbody').innerText")
    assert notes(ui) == ["Newer"]
    ui.by_text("Cancel")


def reopen(ui):
    """Read the journal again, as a newly opened window would."""
    ui.js("document.documentElement.dataset.ready='';location.reload()")
    ui.wait('document.documentElement?.dataset.ready==="yes"', 45)
    ui.click('#sidebar [data-screen="market"]')
    ui.click("#mk-explore")
    ui.wait("document.querySelector('.pp-row')")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    args = parser.parse_args()
    with desktop_case(capture_dir=args.capture) as ui:
        clear_after_another_window_saves(ui)
        fresh_confirmation_clears(ui)
        emptied_elsewhere(ui)
        interrupted_clear(ui)
        print("Paper windows smoke passed")
