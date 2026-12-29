"""Exercise search scopes and the single floating chat window with synthetic local data."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from aether import desktop, generation, inbox_remote, models
from aether.genio import Call
from tests.desktop_case import desktop_case
from tests.inbox_smoke import mailbox, select, start_connection, wait_connected


def exercise(ui):
    wait, js = ui.wait, ui.js
    window = ui.window
    window.activateWindow()
    window.setFocus()

    def key(code, modifiers=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(window.focusProxy(), code, modifiers)

    def find(term):
        key(Qt.Key_K, Qt.ControlModifier)
        wait("document.activeElement?.id === 'quick-find'")
        ui.write("#quick-find", term)
        wait("!document.querySelector('.quick-footer').innerText.includes('Searching locally')")

    def close():
        key(Qt.Key_Escape)
        wait("!document.querySelector('#quick-palette').open")
        assert not js("document.querySelector('#quick-palette').childElementCount")

    def choose(title):
        wait("document.querySelector('#quick-results strong')?.textContent===" + json.dumps(title))
        key(Qt.Key_Return)
        wait("!document.getElementById('quick-palette').open")

    def compact():
        key(Qt.Key_Space, Qt.ControlModifier | Qt.ShiftModifier)
        wait("document.body.classList.contains('quick-mini') && innerWidth < 500")
        assert window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
        assert window.minimumWidth() < 400

    full = bool(js("document.querySelector('#rail')"))
    find("")
    assert js("document.getElementById('quick-inbox').disabled")
    assert js("document.getElementById('quick-vault').disabled")
    key(Qt.Key_Down)
    wait("document.querySelector('[aria-selected=true] strong')?.innerText==='Float assistant'")
    key(Qt.Key_End)
    wait("document.querySelector('[aria-selected=true] strong')?.innerText==='Keyboard & layout'")
    close()
    find("assistant")
    choose("Assistant")
    wait("document.body.dataset.page==='chat'")
    ui.write("#prompt", "Quiet landscape")
    ui.click("#new")
    ui.write("#prompt", "Another draft")
    find("landscape")
    choose("Draft · Quiet landscape")
    wait("document.querySelector('#prompt').value==='Quiet landscape'")
    ui.write("#prompt", "Revised shoreline")
    wait(
        "document.querySelector('#sessions .current .truncate').textContent==='Draft · Revised shoreline'"
    )
    assert "Revised shoreline" in js(
        "document.querySelector('#sessions .current .session-move').getAttribute('aria-label')"
    )
    find("landscape")
    assert "landscape" not in js("document.querySelector('#quick-results').innerText")
    close()
    ui.click("#new")
    find("landscape")
    assert "landscape" not in js("document.querySelector('#quick-results').innerText")
    close()
    find("shoreline")
    choose("Draft · Revised shoreline")
    wait("document.querySelector('#prompt').value==='Revised shoreline'")

    ui.wait("window.innerWidth > 960")
    ui.js("document.querySelector('.quick-grip').focus()")
    wait("document.activeElement.classList.contains('quick-grip')")
    width = js("document.querySelector('#sidebar').offsetWidth")
    key(Qt.Key_Right)
    wait(f"document.querySelector('#sidebar').offsetWidth === {width + 10}")
    ui.click("#quick-open")
    ui.click("button[aria-label='Keyboard & layout']")
    ui.wait("document.querySelector('#quick-density')")
    select(ui, "#quick-density", "dense")
    assert js("document.body.classList.contains('quick-dense')")
    ui.by_text("Reset sidebar width")
    ui.by_text("Done")
    ui.wait("!document.querySelector('#dialog').open")
    assert js("document.querySelector('#sidebar').offsetWidth") == width
    ui.capture("assistant")

    compact()
    assert js("document.querySelector('#prompt').value") == "Revised shoreline"
    ui.write("#prompt", "Draft in miniature")
    ui.check_size()
    ui.capture("floating")
    window.resize(352, 380)
    wait("innerWidth < 370")
    ui.check_size()
    ui.click("#quick-open")
    ui.capture("small-search")
    close()
    ui.click("#quick-toggle")
    wait("!document.body.classList.contains('quick-mini') && innerWidth >= 720")
    assert not window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert window.minimumWidth() == 720
    assert js("document.querySelector('#prompt').value") == "Draft in miniature"

    if full:
        ui.app.planner.save(
            [
                {
                    "kind": "event",
                    "day": "2031-04-16",
                    "time": "09:00",
                    "end": "",
                    "name": "Morning session",
                    "note": "Cedar path",
                    "done": False,
                }
            ]
        )
        find("cedar")
        choose("Morning session")
        wait(
            "document.querySelector('.cal-day[data-day=\"2031-04-16\"]')?.getAttribute('aria-pressed')==='true'"
        )

    find("Obsidian")
    choose("Obsidian")
    directory = ui.root / "notes"
    directory.mkdir()
    (directory / "Alpine lake.md").write_text("Follow the upper trail.", encoding="utf-8")
    (directory / "Woods.md").write_text("Bring a lantern.", encoding="utf-8")
    with patch.object(desktop.QFileDialog, "getExistingDirectory", return_value=str(directory)):
        ui.click("#vault-connect")
        wait("document.querySelector('.vault-body')")
    with patch.object(ui.app.vault, "search", wraps=ui.app.vault.search) as search:
        find("lantern")
        search.assert_not_called()
        ui.click("#quick-vault")
        wait("document.querySelector('#quick-results').innerText.includes('Woods')")
        assert search.call_count == 1
        ui.capture("search")
        choose("Woods")
        wait("document.querySelector('.vault-body')?.innerText.includes('lantern')")
        find("lantern")
        search.assert_called_once()
        assert "Woods" not in js("document.querySelector('#quick-results').innerText")
        close()

    ui.app.dispatch("privacy", {"inbox": True})
    ui.click("#privacy")
    wait("document.querySelector('#privacyPage .card')")
    find("inbox")
    choose("Inbox")
    wait("document.querySelector('#in-draft')")
    reply = {"messages": mailbox("gmail", 1), "warnings": []}
    with patch.object(inbox_remote, "fetch_messages", return_value=reply) as poll:
        start_connection(ui, "gmail", "Dry run")
        wait_connected(ui, "Dry run")
        find("planters")
        assert "Delivery" not in js("document.querySelector('#quick-results').innerText")
        ui.click("#quick-inbox")
        choose("Delivery")
        wait("document.querySelector('.in-body')?.innerText.includes('Planters')")
        poll.assert_called_once()

    compact()
    find("privacy")
    choose("Privacy & keys")
    wait("!document.body.classList.contains('quick-mini') && innerWidth >= 720")
    ui.by_text("Clear session")
    ui.click("#dialogactions .danger")
    wait("!document.querySelector('#inbox').childElementCount")
    find("miniature")
    assert "Draft in miniature" not in js("document.querySelector('#quick-results').innerText")
    assert js("document.getElementById('quick-inbox').disabled")
    assert js("document.getElementById('quick-vault').disabled")
    assert not js("document.body.classList.contains('quick-dense')")
    close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    with (
        patch.object(Call, "send", side_effect=AssertionError("No external calls")) as calls,
        patch.object(models, "_open", side_effect=AssertionError("No downloads")) as downloads,
        patch.object(generation, "generate", side_effect=AssertionError("No prompts")) as prompts,
        desktop_case(capture_dir=parser.parse_args().capture) as ui,
    ):
        exercise(ui)
        calls.assert_not_called()
        downloads.assert_not_called()
        prompts.assert_not_called()
    print("Local search, private sources, compact chat and session clearing passed.")


if __name__ == "__main__":
    main()
