"""Native desktop review, policy, request ledger and synthetic key service."""

import json
import sys
import threading
from pathlib import Path
from unittest.mock import patch

from aether import generation
from tests.desktop_case import desktop_case
from tests.inbox_smoke import request, select
from tests.test_cloud_models import REPLIES, reply


def delayed_inbox_approval(ui):
    """An approved request can finish in the background without owning the next dialog."""
    nav = "#sidebar [data-screen=inbox]"
    ui.click(nav)
    ui.wait("document.querySelector('#in-draft')")
    original = "Contact training@example.test before Friday."
    ui.write("#in-draft", original)
    prompt = request(ui, "refine")
    assert original in prompt
    model = ui.js("document.querySelector('#write-model option[value^=\"openai/\"]').value")
    select(ui, "#write-model", model)
    ui.click("#write-go")
    ui.wait("document.querySelector('.sharing-review')")
    assert "Inbox drafts" in ui.js("document.querySelector('.sharing-review').textContent")
    assert ui.js("document.querySelector('.shared-exact').textContent") == prompt
    ui.by_text("Edit text")
    edited = "Please refine this reminder to the training team."
    ui.write(".shared-text textarea", edited)
    assert ui.js("document.querySelector('#dialogactions .primary').disabled")
    ui.by_text("Review edits")
    assert ui.js("document.querySelector('.shared-exact').textContent") == edited

    started, release, sent = threading.Event(), threading.Event(), threading.Event()
    dispatch = ui.app.dispatch

    def delayed(action, args):
        if action == "cloud-approve":
            started.set()
            assert release.wait(12)
        return dispatch(action, args)

    def generate(*args, **kwargs):
        sent.set()
        return {"text": "Synthetic suggestion."}

    with (
        patch.object(ui.app, "dispatch", side_effect=delayed),
        patch.object(generation, "generate", side_effect=generate) as mock,
    ):
        try:
            ui.click("#dialogactions .primary")
            ui.wait_event(started)
            ui.click("#sidebar [data-screen=chat]")
            ui.click("#topmodel")
            ui.wait("document.querySelector('#dialog[open] .choice')")
        finally:
            release.set()
        ui.wait_event(sent)
        mock.assert_called_once()
        assert mock.call_args.args[0]["prompt"] == edited
        assert ui.js("!!document.querySelector('#dialog[open] .choice')")
        ui.click("#close")
        ui.click(nav)
        ui.wait(
            "document.querySelector('.in-suggestion .in-body')?.textContent==='Synthetic suggestion.'"
        )
        assert ui.js("document.querySelector('#in-draft').value") == original
        assert not ui.app.reviews._grants


def exercise(ui):
    from PySide6.QtTest import QTest

    click, wait, js, write = ui.click, ui.wait, ui.js, ui.write
    saved, calls = {}, []
    synthetic = "synthetic-session-only-value"

    def credential(action, account, secret):
        calls.append(action)
        if action == "save":
            saved[account] = secret.value
        if action == "load":
            return saved[account]
        if action == "delete":
            del saved[account]

    # No real OS credential service or internet requests.
    ui.app.credentials.name = "Simulated credential service"
    ui.app.credentials._call = credential
    if js("!!document.getElementById('rail')"):
        click("#rail [data-screen=chat]")
    click("#privacy")
    click("#privacyPage [aria-label='Cloud APIs']")
    click("#dialogactions .primary")
    wait("document.querySelector('.switch.enabled')")
    write(".keyrow input", synthetic)
    click(".keyrow button")
    wait("document.querySelector('.keyrow input').placeholder.includes('added')")
    assert not calls and not saved
    click("#device-keys-openai summary")
    click("#device-save-openai")
    click("#dialogactions .secondary")
    assert not calls
    click("#device-save-openai")
    click("#dialogactions .primary")
    wait("document.querySelector('#toast').textContent.includes('Key saved in')")
    assert calls == ["save"] and list(saved.values()) == [synthetic.encode()]
    click("#privacyPage [aria-label='Remove session key']")
    wait("!document.querySelector('#cloud-options-openai')")
    assert not ui.app.keys and saved
    click("#device-keys-openai summary")
    click("#device-load-openai")
    click("#dialogactions .primary")
    wait("document.querySelector('#cloud-options-openai')")
    assert calls == ["save", "load"] and ui.app.keys["openai"] == synthetic
    assert synthetic not in js("document.body.innerText")
    assert js(
        "Array.from(document.querySelectorAll('input')).every(x=>!x.value.includes('synthetic-session'))"
    )

    def toggle():
        click("#feature-chat")
        wait("document.querySelector('#feature-chat').innerText==='Ask first'")

    click("#cloud-features summary")
    assert not js("!!document.querySelector('#feature-linked')")
    toggle()
    ui.window.resize(720, 580)
    QTest.qWait(170)
    ui.check_size()
    ui.js("document.querySelector('#cloud-features').scrollIntoView()")
    ui.capture("permissions-narrow")
    ui.window.resize(1380, 900)
    ui.js("document.querySelector('#cloud-features').scrollIntoView()")
    ui.capture("permissions")
    click("#new")
    click("#topmodel")
    click('#dialog input[aria-label="OpenAI"]')
    click("#dialogactions .primary")
    original = "Remind contact@example.test to review the draft. Call +1 202 555 0115."
    write("#prompt", original)
    click("#send")
    wait("document.querySelector('#toast').textContent.includes('blocked in Privacy')")
    assert not js("document.querySelector('#dialog').open")
    assert ui.app.jobs.monitor.rows() == []
    click("#privacy")
    click("#cloud-features summary")
    click("#feature-chat")
    click("#dialogactions .primary")
    wait("document.querySelector('#feature-chat').innerText==='Block'")
    click("#sidebar [data-screen=chat]")
    assert js("document.querySelector('#prompt').value") == original
    click("#send")
    wait("document.querySelector('.sharing-review')")
    ui.by_text("Check sensitive data")
    assert js("document.querySelector('#dialogactions .primary').disabled")
    assert js("document.querySelector('.shared-exact').textContent") == original
    assert js("document.querySelector('.shared-suggestion').textContent") == (
        "Remind [Email] to review the draft. Call [Phone]."
    )
    ui.capture("redaction-preview")
    ui.by_text("Keep current text")
    assert js("document.querySelector('.shared-exact').textContent") == original
    ui.by_text("Check sensitive data")
    ui.by_text("Apply redactions")
    assert "[Email]" in js("document.querySelector('.shared-exact').textContent")
    ui.by_text("Restore original")
    assert js("document.querySelector('.shared-exact').textContent") == original
    click("#close")
    assert ui.app.jobs.monitor.rows() == [] and not ui.app.reviews._grants

    click("#send")
    ui.by_text("Check sensitive data")
    ui.by_text("Apply redactions")
    ui.by_text("Edit text")
    assert js("document.querySelector('#dialogactions .primary').disabled")
    final = "Remind the team to review the draft."
    write(".shared-text textarea", final)
    ui.by_text("Review edits")
    assert js("document.querySelector('.shared-exact').textContent") == final
    with patch("http.client.HTTPSConnection") as https:
        reply(https, REPLIES["openai"])
        click("#dialogactions .primary")
        wait("document.querySelector('.prose')?.textContent==='ok'")
        https.return_value.request.assert_called_once()
        prompt = https.return_value.request.call_args.args[2].decode()
        assert final in prompt and "contact@" not in prompt
    assert not ui.app.reviews._grants
    assert "contact@" in js("document.querySelector('#messages').textContent")
    click("#privacy")
    click("#request-monitor summary")
    wait("document.querySelector('.request-line')?.innerText.includes('api.openai.com')")
    assert "Assistant" in js("document.querySelector('.request-list').innerText")
    for text in (final, original, synthetic):
        assert text not in js("document.querySelector('.request-list').innerText")
        assert text not in json.dumps(ui.app.dispatch("state", {}))
    ui.js("document.querySelector('#request-monitor').scrollIntoView()")
    ui.capture("request-monitor")
    ui.by_text("Clear monitor")
    click("#dialogactions .danger")
    wait("!document.querySelector('.request-line')")
    assert not ui.app.jobs.monitor.rows()
    delayed_inbox_approval(ui)
    click("#privacy")
    click("#device-keys-openai summary")
    click("#device-delete-openai")
    click("#dialogactions .danger")
    wait("!document.querySelector('#cloud-options-openai')")
    assert calls == ["save", "load", "delete"]
    assert not saved and not ui.app.keys


if __name__ == "__main__":
    with desktop_case(capture_dir=Path(sys.argv[1]) if len(sys.argv) > 1 else None) as ui:
        exercise(ui)
    print("Scoped reviews, local redactions, OS key controls and request monitor passed.")
