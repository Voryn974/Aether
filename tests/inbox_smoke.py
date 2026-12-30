"""Test Inbox polling and reviewed writing in a disposable desktop, with no network."""

import argparse
import json
import threading
import time
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest

from aether import desktop, generation, inbox_remote
from tests.desktop_case import desktop_case

_NAV = "#sidebar [data-screen=inbox]"
_DRAFT = "I can make the afternoon session. Please reserve a seat."
_PROFILE = "Use our community garden sign-off."
_FIRST = "The next workshop starts at 2 pm."
_UPDATE = "The workshop now starts at 3 pm."
_SECOND = "Planters will arrive tomorrow."
_NEW = "Two volunteers have signed up."


def mailbox(service, version):
    def message(key, day, subject, text):
        return {
            "source": "Gmail" if service == "gmail" else "Outlook",
            "id": key,
            "sender": "Garden team",
            "subject": subject,
            "text": text,
            "date": f"2025-05-{day:02}T14:00:00+00:00",
        }

    if service == "outlook":
        # IDs are unique per connected account, not across unrelated providers.
        result = [message("a1", 11, "Supplies", "We have enough tools for Saturday.")]
        if version > 1:
            result.insert(0, message("a4", 15, "Saturday plan", "The tools are ready."))
        return result
    updated = version > 1
    entries = [
        message(
            "a1", 13, "Workshop update" if updated else "Workshop", _UPDATE if updated else _FIRST
        ),
        message("a2", 12, "Delivery", _SECOND),
    ]
    if updated:
        entries.insert(0, message("a3", 14, "Volunteer roster", _NEW))
    return entries


def select(ui, selector, value):
    ui.js(
        "{const input=document.querySelector("
        + json.dumps(selector)
        + ");input.value="
        + json.dumps(value)
        + ";input.dispatchEvent(new Event('change',{bubbles:true}))}"
    )


def start_connection(ui, service, label):
    ui.click("#in-add")
    ui.wait("document.querySelector('#in-service')")
    ui.click("#in-allow")
    select(ui, "#in-service", service)
    assert not ui.js("document.querySelector('#in-allow').checked")
    ui.write("#in-alias", label)
    ui.write("#in-token", "simulated-access")
    ui.click("#in-allow")
    select(ui, "#in-interval", "60" if service == "outlook" else "0")
    assert not ui.js("document.querySelector('#in-allow').checked")
    ui.click("#in-connect")
    ui.wait("document.querySelector('#dialog-status').textContent.includes('Review')")
    ui.click("#in-allow")
    ui.click("#in-connect")
    ui.wait("!document.querySelector('#dialog').open")


def wait_connected(ui, label):
    ui.wait(
        "document.querySelector('.in-status').innerText.includes("
        + json.dumps(label + " · Checked")
        + ")",
        12,
    )
    assert not ui.js("document.body.textContent.includes('simulated-access')")


def scheduled_refresh(ui, reads):
    # Exercise the regular timer with Inbox hidden, advancing only the disposable
    # renderer clock and the corresponding simulated service cooldown.
    ui.click("#sidebar [data-screen=chat]")
    with ui.app.lock:
        for source in ui.app.inbox._connections.values():
            if source.service == "outlook":
                source.next_poll = 0
    ui.js("window.testClock=Date.now;Date.now=()=>window.testClock()+61000")
    try:
        end = time.monotonic() + 6
        while reads.count("outlook") < 2 and time.monotonic() < end:
            QTest.qWait(80)
        assert reads.count("outlook") == 2
    finally:
        ui.js("Date.now=window.testClock;delete window.testClock")
    ui.click(_NAV)
    ui.wait("document.querySelectorAll('.in-items .in-message').length===5", 10)
    assert ui.js("document.querySelector('#in-draft').value") == _DRAFT


def request(ui, action):
    ui.click("#in-" + action)
    ui.wait(
        "document.querySelector('#dialog').open && document.querySelector('#write-model') && document.querySelector('#write-exact')",
        15,
    )
    return ui.js("document.querySelector('#write-exact').value")


def cloud(ui, expected, accept):
    model = ui.js("document.querySelector('#write-model option[value^=\"openai/\"]').value")
    select(ui, "#write-model", model)
    ui.write("#dialogbody .effort-slider", "2")
    ui.click("#write-go")
    ui.wait("document.querySelector('#dialogtitle').textContent==='Send to cloud?'")
    assert ui.js("document.querySelector('#dialogbody').textContent.includes('medium effort')")
    assert ui.js("document.querySelector('#dialogbody pre').textContent") == expected
    ui.click("#dialogactions .primary" if accept else "#dialogactions .secondary")
    if not accept:
        ui.wait("document.querySelector('#write-model')")
        ui.click("#dialogactions .secondary")


def new_email_context(ui):
    vault = ui.root / "Garden"
    vault.mkdir()
    (vault / "Seeds.md").write_text("Full note to exclude.", encoding="utf-8")
    with patch.object(desktop.QFileDialog, "getExistingDirectory", return_value=str(vault)):
        ui.by_text("Obsidian note")
        ui.by_text("Choose vault folder")
        ui.click(".vault-choices button")
    ui.wait("document.querySelector('#dialogbody textarea')")
    ui.write("#dialogbody textarea", "Chosen excerpt only.")
    ui.by_text("Add to draft")
    ui.wait("document.querySelectorAll('.in-items .in-message').length===1")
    assert ui.js("document.querySelector('.in-context summary').textContent.includes('1 attached')")
    assert ui.js("document.querySelector('#in-draft').value") == ""
    ui.write("#in-instructions", "Invite volunteers to the garden.")
    exact = request(ui, "generate")
    assert "Write a new email" in exact and "selected message" not in exact
    assert "Invite volunteers" in exact and "Chosen excerpt only." in exact
    assert "Full note to exclude." not in exact
    ui.by_text("Cancel")
    ui.click("button[aria-label='Discard draft']")
    ui.by_text("Discard")
    ui.wait("!document.querySelector('.in-items .in-message')")


def exercise(ui, reads, writes, started, stopped, first_mail):
    if ui.js("!!document.getElementById('rail')"):
        ui.click("#rail [data-screen=chat]")
    ui.click(_NAV)
    ui.wait("document.querySelector('#in-add')", 15)
    ui.click("#in-add")
    ui.wait("document.querySelector('#dialogtitle').textContent==='Inbox connections'")
    assert not ui.js("!!document.querySelector('#in-token')") and not reads
    ui.click("#dialogactions .secondary")
    ui.app.dispatch("privacy", {"inbox": True, "cloud": True})
    ui.app.dispatch("key", {"provider": "openai", "key": "simulated-session-key"})
    ui.click("#privacy")
    ui.wait("document.querySelector('#privacyPage .keyrow')")
    ui.click(_NAV)
    ui.wait("document.querySelector('#in-draft')", 15)
    new_email_context(ui)
    start_connection(ui, "gmail", "Community")
    # Let the first account refresh select a message during a blank draft's note review.
    ui.by_text("Obsidian note")
    ui.click(".vault-choices button")
    ui.wait("document.querySelector('#dialogbody textarea')")
    first_mail.set()
    wait_connected(ui, "Community")
    ui.by_text("Add to draft")
    ui.wait("document.querySelector('#toast').textContent.includes('draft changed')")
    assert not ui.js(
        "document.querySelector('.in-context summary').textContent.includes('attached')"
    )
    ui.wait("document.querySelectorAll('.in-items .in-message').length===2")
    assert reads == ["gmail"] and not writes
    assert ui.js("document.querySelector('.in-original .in-body').textContent") == _FIRST
    ui.write("#in-draft", _DRAFT)
    # Move the test connection's cooldown forward without changing any production timers.
    with ui.app.lock:
        for source in ui.app.inbox._connections.values():
            source.next_poll = 0
    ui.click("button[aria-label='Refresh sources']")
    ui.wait("document.querySelectorAll('.in-items .in-message').length===3", 12)
    assert reads == ["gmail", "gmail"] and not writes
    assert ui.js("document.querySelector('.in-original .in-body').textContent") == _UPDATE
    assert ui.js("document.querySelector('.in-original h3').textContent") == "Workshop update"
    assert ui.js("document.querySelector('#in-draft').value") == _DRAFT
    exact = request(ui, "generate")
    assert (
        "Write a reply" in exact
        and _UPDATE in exact
        and _FIRST not in exact
        and "Workshop update" in exact
    ), exact
    assert _DRAFT not in exact and _SECOND not in exact and _NEW not in exact
    cloud(ui, exact, False)
    assert not writes
    ui.click(".in-context summary")
    ui.by_text("Add preferences")
    ui.write("#in-profile", _PROFILE)
    ui.click("#dialogactions .primary")
    assert not ui.js("document.querySelector('#in-personal').checked")
    review = request(ui, "refine")
    assert _DRAFT in review and _PROFILE not in review and _UPDATE not in review
    ui.by_text("Scan Ollama")
    ui.wait("document.querySelector('#write-model option[value^=\"ollama/\"]')", 15)
    select(ui, "#write-model", "ollama/sample-local")
    ui.click("#write-go")
    ui.wait("document.querySelector('.in-suggestion .in-body')", 15)
    assert len(writes) == 1 and writes[0]["provider"] == "ollama" and writes[0]["prompt"] == review
    assert ui.js("!!document.querySelector('.in-suggestion .notice.truncated')")
    assert ui.js("document.querySelector('#in-draft').value") == _DRAFT
    ui.by_text("Use suggestion")
    assert (
        ui.js("document.querySelector('#in-draft').value")
        == "Please save a seat for the afternoon session."
    )
    ui.click("button[aria-label='Undo replacement']")
    assert ui.js("document.querySelector('#in-draft').value") == _DRAFT
    ui.click("#in-original")
    ui.click("#in-personal")
    refined = request(ui, "refine")
    assert _UPDATE in refined and _PROFILE in refined and _DRAFT in refined
    assert _SECOND not in refined and _NEW not in refined
    cloud(ui, refined, False)
    assert len(writes) == 1
    exact = request(ui, "refine")
    assert exact == refined
    cloud(ui, exact, True)
    ui.wait("document.querySelector('.in-suggestion .in-body')", 15)
    assert len(writes) == 2 and writes[-1]["prompt"] == refined
    assert not ui.js("!!document.querySelector('.in-suggestion .notice.truncated')")
    assert writes[-1]["options"]["effort"] == "medium"
    assert ui.js("document.querySelector('#in-draft').value") == _DRAFT
    ui.capture("inbox-refine")
    ui.click("button[aria-label='Dismiss suggestion']")
    # An additional message is included only by explicit selection.
    ui.by_text("Message")
    ui.wait("document.querySelectorAll('#dialogbody .in-message').length===2")
    ui.click("#dialogbody .in-message")
    exact = request(ui, "generate")
    assert _UPDATE in exact and _PROFILE in exact and _NEW in exact
    assert _DRAFT not in exact and _SECOND not in exact
    revised = exact + "\n\nKeep it short."
    ui.write("#write-exact", revised)
    ui.capture("inbox-review")
    cloud(ui, revised, True)
    ui.wait("document.querySelector('.in-suggestion .in-body')", 15)
    assert len(writes) == 3 and writes[-1]["prompt"] == revised
    assert writes[-1]["options"]["effort"] == "medium"
    assert not any(r.get("history") for r in writes)
    start_connection(ui, "outlook", "Projects")
    wait_connected(ui, "Projects")
    ui.wait("document.querySelectorAll('.in-items .in-message').length===4")
    assert reads[-1] == "outlook"
    assert ui.js("document.querySelector('#in-draft').value") == _DRAFT
    ui.capture("inbox-sources")
    scheduled_refresh(ui, reads)
    ui.write("#in-search", "Supplies")
    ui.click(".in-items .in-message")
    assert ui.js("document.querySelector('#in-draft').value") == ""
    assert not ui.js("document.querySelector('#in-personal').checked")
    ui.write("#in-draft", "Thank you.")
    ui.write("#in-search", "Workshop")
    ui.click(".in-items .in-message")
    assert ui.js("document.querySelector('#in-draft').value") == _DRAFT
    assert ui.js("document.querySelector('.in-suggestion .in-body').textContent").startswith(
        "Thank you"
    )
    ui.click("button[aria-label='Dismiss suggestion']")
    # Simulate a slow local writer, then cancel. A late answer cannot replace the draft.
    request(ui, "refine")
    select(ui, "#write-model", "ollama/sample-local")
    ui.click("#write-go")
    ui.wait("document.querySelector('.in-compose button.danger')", 12)
    ui.wait_event(started)
    ui.click(".in-compose button.danger")
    ui.wait(
        "document.querySelector('#in-refine') && !document.querySelector('#in-refine').disabled", 12
    )
    ui.wait_event(stopped)
    assert not ui.js("!!document.querySelector('.in-suggestion')")
    assert ui.js("document.querySelector('#in-draft').value") == _DRAFT
    # A handoff requires an explicit decision when another reply is open.
    ui.click("#sidebar [data-screen=committee]")
    ui.wait("document.querySelectorAll('.cm-chip').length===1", 15)
    ui.write("#cm-prompt", "Propose a brief acknowledgement.")
    ui.click("#cm-start")
    ui.by_text("Send once")
    ui.wait("document.querySelector('.cm-answer')", 15)
    ui.by_text("Choose")
    for selector in ("#close", "#dialogactions .secondary"):
        ui.by_text("Email draft")
        ui.wait("document.querySelector('#dialogtitle').textContent==='Use as a reply?'")
        ui.click(selector)
        ui.wait("!document.querySelector('#dialog').open")
        assert ui.js("document.body.dataset.page==='committee'")
    ui.by_text("Email draft")
    ui.by_text("Use as suggestion")
    ui.wait("document.body.dataset.page==='inbox'&&document.querySelector('.in-suggestion')")
    assert ui.js("document.querySelector('#in-draft').value") == _DRAFT
    assert "Committee" in ui.js("document.querySelector('.in-suggestion').textContent")
    assert ui.js("!!document.querySelector('.in-suggestion .notice.truncated')")
    ui.click("button[aria-label='Dismiss suggestion']")
    ui.write("#in-search", "")
    ui.click("#in-sources")
    ui.click("#dialogbody .card .danger")
    ui.click("#dialogactions .danger")
    ui.wait("document.querySelectorAll('#dialogbody .card').length===1")
    ui.by_text("Done")
    ui.wait("document.querySelectorAll('.in-items .in-message').length===2")
    assert not ui.js("document.querySelector('#inbox').textContent.includes('Workshop update')")
    # An explicit message attachment alone also creates a draft row.
    ui.by_text("New draft")
    ui.by_text("Message")
    ui.click("#dialogbody .in-message")
    ui.wait("document.querySelectorAll('.in-items .in-message').length===3")
    ui.click("button[aria-label='Remove Saturday plan']")
    ui.wait("document.querySelectorAll('.in-items .in-message').length===2")
    ui.window.resize(720, 580)
    ui.wait("window.innerWidth<800")
    ui.check_size()
    ui.click("#privacy")
    ui.by_text("Clear session")
    ui.click("#dialogactions .danger")
    ui.wait("!document.querySelector('#inbox').childElementCount")
    ui.click(_NAV)
    ui.wait("document.querySelector('#in-draft')")
    assert ui.js("document.querySelector('#in-draft').value") == ""
    assert not ui.js("!!document.querySelector('.in-items .in-message')")
    assert not ui.app.inbox._connections and not ui.app.keys
    assert len(writes) == 5 and reads == ["gmail", "gmail", "outlook", "outlook"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    reads, writes = [], []
    started, stopped = threading.Event(), threading.Event()
    first_mail = threading.Event()

    def read(service, token, channel, limit, cancelled):
        assert token == "simulated-access" and channel == "" and limit == 10
        assert first_mail.wait(15)
        reads.append(service)
        return {"messages": mailbox(service, reads.count(service)), "warnings": []}

    def write(request, *, cancelled, **kwargs):
        writes.append(request)
        if len(writes) == 4:
            started.set()
            end = time.monotonic() + 5
            while not cancelled() and time.monotonic() < end:
                time.sleep(0.02)
            if cancelled():
                stopped.set()
            return {"text": "Do not use this late result."}
        return {
            "text": "Thank you for the update. I look forward to the workshop."
            if len(writes) == 3
            else "Please save a seat for the afternoon session.",
            "truncated": len(writes) in (1, 5),
        }

    with (
        patch.object(inbox_remote, "fetch_messages", side_effect=read),
        patch.object(generation, "discover", return_value=["sample-local"]),
        patch.object(generation, "generate", side_effect=write),
        desktop_case(capture_dir=parser.parse_args().capture) as ui,
        patch.object(ui.app.hub, "hardware", return_value={"llama_server": False}),
        patch.object(ui.app.hub, "inventory", return_value=[]),
        patch.object(ui.app.hub, "catalog", return_value=[]),
    ):
        exercise(ui, reads, writes, started, stopped, first_mail)
    print("Inbox desktop checks passed.")


if __name__ == "__main__":
    main()
