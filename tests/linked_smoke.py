"""Follow drafts through the isolated desktop, without cloud or external services."""

import json
import sys
from datetime import date
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog

from aether import generation, headlines, market, models
from aether.genio import Call
from tests.appearance_smoke import assistant
from tests.desktop_case import desktop_case
from tests.instructions_smoke import choose
from tests.market_smoke import DISCLAIMER

ANSWER = "Review the design on Friday.\nBring two options and a cost estimate."
COMMITTEE = "Use the smaller meeting room and invite the design team."


def field(ui, selector):
    return ui.js(f"document.querySelector({json.dumps(selector)}).value")


def active(ui, page):
    ui.wait(f"document.body.dataset.page==='{page}' && !document.getElementById('dialog').open", 15)


def start(ui, selector, destination):
    ui.click(selector)
    ui.wait("document.querySelector('#linked-destination')")
    if destination:
        choose(ui, "#linked-destination", destination)


def apply(ui, page):
    ui.click("#linked-apply")
    active(ui, page)


def send_one(ui):
    assistant(ui)
    ui.click("#topmodel")
    ui.click("dialog .choice button")
    ui.wait("document.querySelector('dialog input[aria-label=Ollama]').checked")
    ui.by_text("Use model")
    ui.write("#prompt", "Plan the design meeting.")
    ui.click("#send")
    ui.wait("document.querySelector('#messages .linked-action')", 15)
    ui.write("#prompt", "Unsent chat message.")
    ui.check_size()
    ui.capture("linked-answer")


def review(ui):
    start(ui, "#messages .linked-action", "committee")
    assert field(ui, "#linked-text") == ANSWER
    ui.capture("linked-review")
    # A first-ever failure has no previous Committee view to fall back to.
    with patch.object(
        ui.app.hub, "inventory", side_effect=ValueError("Unavailable for this check.")
    ):
        ui.click("#linked-apply")
        ui.wait(
            "!document.querySelector('#linked-apply').disabled && !document.querySelector('#linked-feedback').hidden"
        )
        assert ui.js(
            "document.body.dataset.page==='chat' && !document.querySelector('#chat').hidden"
        )
        assert field(ui, "#linked-text") == ANSWER
    ui.click("#close")
    active(ui, "chat")
    assert field(ui, "#prompt") == "Unsent chat message."

    # Cancelling a slow first load also restores the source and skips placement.
    loading, resume = Event(), Event()

    def delayed():
        loading.set()
        assert resume.wait(12)
        return []

    with patch.object(ui.app.hub, "inventory", side_effect=delayed):
        start(ui, "#messages .linked-action", "committee")
        try:
            ui.click("#linked-apply")
            ui.wait_event(loading)
            ui.click("#close")
        finally:
            resume.set()
        active(ui, "chat")
    assert field(ui, "#prompt") == "Unsent chat message."
    assert field(ui, "#cm-prompt") == ""
    ui.click("#sidebar [data-screen=committee]")
    ui.wait("document.querySelector('#committee:not([hidden]) .cm-chip')", 15)
    ui.write("#cm-prompt", "My existing prompt.")
    ui.click("#sidebar [data-screen=chat]")
    ui.js("""{
        const range = new Range();
        range.selectNodeContents(document.querySelector("#messages .prose").firstChild);
        range.setEnd(range.startContainer,6);
        const selection=getSelection();selection.removeAllRanges();selection.addRange(range);
    }""")
    start(ui, "#messages .linked-action", "committee")
    assert field(ui, "#linked-text") == "Review"
    ui.write("#linked-text", ANSWER)
    assert (
        ui.js("document.querySelector('#linked-output').textContent")
        == "My existing prompt.\n\n" + ANSWER
    )
    choose(ui, "#linked-mode", "replace")
    assert ui.js("document.querySelector('#linked-apply').disabled")
    ui.click("#linked-replace")
    assert not ui.js("document.querySelector('#linked-apply').disabled")
    ui.write("#linked-text", ANSWER)
    assert not ui.js("document.querySelector('#linked-replace').checked")
    # A destination edited after review cannot use the old replacement consent.
    ui.click("#linked-replace")
    ui.write("#cm-prompt", "Updated existing draft.")
    ui.click("#linked-apply")
    ui.wait("document.querySelector('#linked-feedback').textContent.includes('changed')")
    assert field(ui, "#cm-prompt") == "Updated existing draft."
    assert field(ui, "#linked-mode") == "append"
    ui.capture("linked-append")
    # A failed local inventory read must keep both the existing draft and edits.
    with patch.object(
        ui.app.hub, "inventory", side_effect=ValueError("Unavailable for this check.")
    ):
        ui.click("#linked-apply")
        ui.wait(
            "!document.querySelector('#linked-apply').disabled && !document.querySelector('#linked-feedback').hidden"
        )
        assert field(ui, "#linked-text") == ANSWER
        assert field(ui, "#cm-prompt") == "Updated existing draft."
    choose(ui, "#linked-mode", "replace")
    ui.window.resize(720, 580)
    ui.wait("innerWidth<=720")
    ui.check_size()
    ui.capture("linked-compact")
    ui.window.resize(1380, 900)
    ui.wait("innerWidth>=1380")
    ui.click("#linked-replace")
    apply(ui, "committee")
    assert field(ui, "#cm-prompt") == ANSWER
    assert not ui.js("document.querySelector('.cm-card')")


def use_committee(ui, calls):
    ui.click("#cm-start")
    ui.by_text("Run locally")
    ui.wait("document.querySelector('.cm-card .linked-action')", 20)
    assert calls.call_count == 1
    start(ui, ".cm-card .linked-action", "inbox")
    assert field(ui, "#linked-text") == COMMITTEE
    apply(ui, "inbox")
    assert field(ui, "#in-draft") == COMMITTEE
    ui.write("#in-subject", "Unrelated subject")
    ui.write("#in-draft", "Keep this draft.")
    start(ui, ".in-detail .linked-action", "chat")
    assert field(ui, "#linked-text") == "Keep this draft."
    assert "Unrelated" not in ui.js("document.querySelector('#dialogbody').textContent")
    apply(ui, "chat")
    assert field(ui, "#prompt") == "Keep this draft."
    ui.click("#sessions .session-open")
    assert field(ui, "#prompt") == "Unsent chat message."
    ui.click("#quick-toggle")
    ui.wait("document.body.classList.contains('quick-mini')")
    start(ui, "#messages .linked-action", "inbox")
    ui.click("#quick-toggle")
    assert ui.js("document.body.classList.contains('quick-mini')")
    assert field(ui, "#linked-text") == ANSWER
    apply(ui, "inbox")
    ui.wait("!document.body.classList.contains('quick-mini') && innerWidth >= 720")
    assert not ui.window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert field(ui, "#in-draft") == ANSWER
    assert ui.js("document.querySelectorAll('.in-message').length") == 2
    ui.click(".in-message")
    assert field(ui, "#in-draft") == "Keep this draft."


def studio(ui):
    ui.click("#sidebar [data-screen=chat]")
    start(ui, "#messages [title='Open in speech studio']", None)
    assert field(ui, "#linked-destination") == "speech"
    ui.write("#linked-text", "Existing script")
    apply(ui, "studio")
    assert field(ui, "#studio-prompt") == "Existing script"
    ui.click("#sidebar [data-screen=chat]")
    start(ui, "#messages [title='Open in speech studio']", None)
    ui.write("#linked-text", "x" * 4001)
    assert ui.js("document.querySelector('#linked-apply').disabled")
    ui.write("#linked-text", "Add this line.")
    apply(ui, "studio")
    assert field(ui, "#studio-prompt") == "Existing script\n\nAdd this line."
    ui.click("#sidebar [data-screen=chat]")
    start(ui, "#messages .linked-action", "image")
    ui.write("#linked-text", "Show a quiet meeting room lit by the morning sun.")
    apply(ui, "studio")
    assert field(ui, "#studio-prompt").startswith("Show a quiet meeting room")


def market_transfer(ui):
    ui.click("#sidebar [data-screen=chat]")
    start(ui, "#messages .linked-action", "market")
    ui.write("#linked-text", "Scout, review BTC volume using demo data.")
    apply(ui, "market")
    assert field(ui, "#mr-question").startswith("Scout,")
    ui.click("#mr-review")
    ui.wait("document.querySelector('.desk-model')")
    choose(ui, ".desk-model", "ollama/Local-Linked")
    ui.click("#dialogactions .primary")
    ui.wait("document.querySelector('#mr-approve')")
    assert field(ui, "#mr-source") == "demo"
    ui.click("#mr-approve")
    ui.wait("document.querySelector('.mr-post .linked-action')", 20)
    start(ui, ".mr-post .linked-action", "vault")
    content = ui.js("document.querySelector('#linked-output').textContent")
    assert content.startswith(DISCLAIMER + "\n\n")
    ui.capture("linked-market")
    ui.click("#linked-apply")
    ui.wait("document.querySelector('#vault-save-text')")
    assert field(ui, "#vault-save-text") == content
    ui.click("#close")


def vault_and_planner(ui, full):
    root = ui.root / "Test vault"
    root.mkdir()
    (root / "Meeting.md").write_text(ANSWER, encoding="utf-8")
    ui.click("#sidebar [data-screen=vault]")
    with patch.object(QFileDialog, "getExistingDirectory", return_value=str(root)):
        ui.click("#vault-connect")
        ui.wait("document.querySelector('.vault-reading .linked-action')")
    ui.click(".vault-reading .linked-action")
    ui.wait("document.querySelector('#linked-destination')")
    assert field(ui, "#linked-text") == ANSWER
    assert ui.js("!!document.querySelector('#linked-destination option[value=calendar]')") == full
    if not full:
        ui.click("#close")
        return
    day = date.today().isoformat()

    def events():
        return [i for i in ui.app.planner.read(day, day)["entries"] if i["kind"] == "event"]

    choose(ui, "#linked-destination", "calendar")
    ui.write("#linked-text", "x" * 2001)
    assert ui.js("document.querySelector('#linked-apply').disabled")
    ui.write("#linked-text", ANSWER)
    ui.click("#linked-apply")
    ui.wait("document.querySelector('.event-form')")
    assert field(ui, ".event-form textarea") == ANSWER
    assert not events()
    ui.write(".event-form input", "Design review")
    ui.click("#dialogactions .primary")
    ui.wait("!document.querySelector('#dialog').open")
    assert [e["name"] for e in events()] == ["Design review"]
    ui.click("#sidebar [data-screen=today]")
    ui.click("#rail [data-screen=calendar]")
    start(ui, ".agenda-line .linked-action", "inbox")
    assert "Design review" in field(ui, "#linked-text")
    apply(ui, "inbox")
    assert "Design review" in field(ui, "#in-draft")


def main(folder=None):
    uid = "a" * 64
    item = dict(
        id=uid,
        file="Local.gguf",
        size=1000,
        kind="chat",
        category="gguf",
        repo="Local library",
        installed=True,
    )
    with (
        desktop_case(capture_dir=folder, isolated=True) as ui,
        patch.object(ui.app.hub, "inventory", return_value=[item]),
        patch.object(ui.app.hub, "_installed", return_value=(SimpleNamespace(**item), None)),
        patch.object(
            ui.app.hub, "hardware", return_value={**ui.app.hub.hardware(), "llama_server": True}
        ),
        patch.object(
            ui.app.committee, "run", return_value={"answers": [{"id": uid, "text": COMMITTEE}]}
        ) as committee,
        patch.object(models, "_memory", return_value=(8 << 30, 4 << 30)),
        patch.object(generation, "discover", return_value=["Local-Linked"]),
        patch.object(generation, "generate", return_value={"text": ANSWER}) as simulate,
        patch.object(
            Call, "send", side_effect=AssertionError("Unexpected external request")
        ) as external,
        patch.object(
            market, "fetch", side_effect=AssertionError("Unexpected price request")
        ) as feed,
        patch.object(
            headlines, "read_headlines", side_effect=AssertionError("Unexpected news request")
        ) as news,
    ):
        full = ui.js("!!document.getElementById('rail')")
        send_one(ui)
        assert simulate.call_count == 1
        review(ui)
        committee.assert_not_called()
        use_committee(ui, committee)
        studio(ui)
        assert simulate.call_count == 1
        market_transfer(ui)
        assert simulate.call_count == 2
        vault_and_planner(ui, full)
        assert simulate.call_count == 2
        assert committee.call_count == 1
        external.assert_not_called()
        feed.assert_not_called()
        news.assert_not_called()
    print("Linked actions, review, draft protection and isolated handoffs passed.")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
