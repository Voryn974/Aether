"""Native desktop review, policy, request ledger and synthetic key service."""

import json
import sys
import threading
from pathlib import Path
from unittest.mock import patch

from aether import generation
from aether.app import Workspace
from aether.credential_store import KeyNotSaved
from tests.desktop_case import desktop_case, hold_reply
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


def permission_focus(ui):
    """Check keyboard ownership, expiry and authoritative state using synthetic data."""
    click, wait, js = ui.click, ui.wait, ui.js
    downloads = "[data-permission=downloads]"
    cloud = "[data-permission=cloud]"
    wait("document.querySelector('[data-permission=downloads]')")
    js("document.querySelector('[data-permission=downloads]').focus()")
    click(downloads)
    click("#dialogactions .secondary")
    wait("document.activeElement.dataset.permission === 'downloads'")
    assert not ui.app.downloads

    # A permission dialog opened before inactivity cannot survive expiry.
    click(downloads)
    wait("document.querySelector('#dialog[open] .permission-review')")
    js("window.dispatchEvent(new Event('aether-expired'))")
    wait("document.querySelector('#toast').textContent.includes('session keys expired')")
    assert not js("document.querySelector('#dialog').open")
    assert not ui.app.downloads

    # Hold a successful change. A repeat must not open a second review or
    # take focus away from the next field when the first response reaches Qt.
    with patch.object(ui.app, "_policy", wraps=ui.app._policy) as change:
        with hold_reply(ui, "privacy") as ready:
            click(downloads)
            click("#dialogactions .primary")
            ui.wait_event(ready)
            assert js("document.querySelector('[data-permission=downloads]').ariaBusy === 'true'")
            click(downloads)
            assert not js("document.querySelector('#dialog').open")
            js("document.querySelector('[data-permission=cloud]').focus()")
        wait("document.querySelector('[data-permission=downloads]').ariaChecked === 'true'")
        assert js("document.activeElement.dataset.permission === 'cloud'")
        change.assert_called_once_with({"downloads": True})

    # Keep a snapshot of the old policy in flight while the second change
    # finishes. Receiving that older snapshot last must not re-enable Cloud.
    click(cloud)
    click("#dialogactions .primary")
    wait("document.querySelector('[data-permission=cloud]').ariaChecked === 'true'")
    with hold_reply(ui, "state") as ready:
        click(downloads)
        ui.wait_event(ready)
        click(cloud)
        wait("document.querySelector('[data-permission=cloud]').ariaChecked === 'false'")
    wait("!document.querySelector('[data-permission=downloads]').hasAttribute('aria-busy')")
    assert js("document.querySelector('[data-permission=cloud]').ariaChecked === 'false'")
    assert js("document.querySelector('.keyrow input').disabled")
    assert not ui.app.cloud and not ui.app.downloads
    click(downloads)
    click("#dialogactions .primary")
    wait("document.querySelector('[data-permission=downloads]').ariaChecked === 'true'")

    # The backend has applied the revocation even if reporting it fails.
    js("document.querySelector('[data-permission=downloads]').focus()")
    with hold_reply(ui, "privacy", fail=True) as ready:
        click(downloads)
        ui.wait_event(ready)
    wait("document.querySelector('#toast').textContent.includes('Delayed privacy failure')")
    assert js("document.activeElement.dataset.permission === 'downloads'")
    assert js("document.querySelector('[data-permission=downloads]').ariaChecked === 'false'")
    assert not ui.app.downloads

    with hold_reply(ui, "privacy") as ready:
        click(downloads)
        click("#dialogactions .primary")
        ui.wait_event(ready)
        click("#sidebar [data-screen=chat]")
        wait("document.activeElement.id === 'prompt'")
    wait("document.querySelector('#scope').textContent === 'Downloads on'")
    assert js("document.activeElement.id === 'prompt'")
    assert js("!document.querySelector('#privacyPage .switch')")

    click("#privacy")
    wait("document.querySelector('[data-permission=downloads]')?.ariaChecked === 'true'")
    js("document.querySelector('[data-permission=cloud]').focus()")
    click(cloud)
    click("#dialogactions .primary")
    wait("document.querySelector('[data-permission=cloud]').ariaChecked === 'true'")
    assert js("document.activeElement.dataset.permission === 'cloud'")
    ui.write(".keyrow input", "unsubmitted-test-draft")
    click(downloads)
    wait("document.querySelector('[data-permission=downloads]').ariaChecked === 'false'")
    assert js("document.querySelector('.keyrow input').value === 'unsubmitted-test-draft'")
    assert not ui.app.keys


def kept_keys(ui, saved, calls, credential):
    """A key added once returns after every reset until the user deletes it."""
    click, wait, js = ui.click, ui.wait, ui.js
    cloud = "[data-permission=cloud]"
    first, second = "synthetic-kept-value", "synthetic-second-value"
    records = {f"Aether/cloud/v1/default/{name}": name for name in ("openai", "anthropic")}

    def settled():
        # The switch shows its new state just before it accepts another press.
        wait("!document.querySelector('[data-permission=cloud]').hasAttribute('aria-busy')")

    def cloud_on():
        settled()
        click(cloud)
        click("#dialogactions .primary")
        wait("document.querySelector('[data-permission=cloud]').ariaChecked === 'true'")

    def cloud_off():
        settled()
        click(cloud)
        wait("document.querySelector('[data-permission=cloud]').ariaChecked === 'false'")
        assert not ui.app.keys

    # A key connected while the switch was off is saved when it turns on.
    ui.write(".keyrow input", first)
    click(".keyrow button")
    wait("document.querySelector('#toast').textContent.includes('for this session')")
    assert not saved
    calls.clear()
    click("#keep-keys")
    wait("!document.querySelector('#keep-keys').hasAttribute('aria-busy')")
    wait("document.querySelector('#keep-keys').ariaChecked === 'true'")
    assert calls == ["save"] and list(saved.values()) == [first.encode()]

    # Add key now saves by itself.
    ui.write("[aria-label*='Claude'][type=password]", second)
    js("document.querySelectorAll('.keyrow button.secondary')[1].click()")
    wait("document.querySelector('#toast').textContent.includes('Key saved in')")
    assert {records[account]: value for account, value in saved.items()} == {
        "openai": first.encode(),
        "anthropic": second.encode(),
    }
    js("document.querySelector('#provider-keys').scrollIntoView()")
    ui.capture("kept-keys")

    # Off and on again, with a partly typed key left alone.
    cloud_off()
    cloud_on()
    wait("document.querySelector('#toast').textContent.includes('Saved keys connected')")
    assert ui.app.keys == {"openai": first, "anthropic": second}
    wait("document.querySelectorAll('.keyrow button.icon').length === 2")

    # Inactivity turns access off. It never touches the saved copies.
    assert ui.app.reset_permissions()
    js("window.dispatchEvent(new Event('aether-expired'))")
    wait("document.querySelector('[data-permission=cloud]').ariaChecked === 'false'")
    assert not ui.app.keys and len(saved) == 2

    # A new process opens with access off and reconnects only after consent.
    again = Workspace(ui.app.hub.root, data_root=ui.app.data_root)
    try:
        again.credentials.name, again.credentials._call = "Simulated", credential
        calls.clear()
        assert not again.cloud and not again.keys and not calls
        again.dispatch("privacy", {"cloud": True})
        again.dispatch("credential-connect", {})
        assert again.keys == {"openai": first, "anthropic": second}
    finally:
        again.close()

    # A slow OS prompt keeps the page usable. A key typed meanwhile wins.
    started, release = threading.Event(), threading.Event()

    def slow(action, account, secret):
        if action == "load" and account.endswith("/openai"):
            started.set()
            assert release.wait(15)
        return credential(action, account, secret)

    ui.app.credentials._call = slow
    try:
        cloud_on()
        ui.wait_event(started)
        ui.write(".keyrow input", "synthetic-newer-value")
        click(".keyrow button")
        wait("document.querySelector('.keyrow input').placeholder === 'Key added'")
    finally:
        release.set()
    wait("document.querySelector('#toast').textContent.includes('Key saved in')")
    assert ui.app.keys == {"openai": "synthetic-newer-value", "anthropic": second}
    assert b"synthetic-newer-value" in saved.values()

    # Opting out while a prompt is open also covers a key already waiting to be saved.
    started.clear()
    release.clear()
    cloud_off()
    kept = dict(saved)
    try:
        cloud_on()
        ui.wait_event(started)
        ui.write(".keyrow input", "synthetic-opted-out")
        click(".keyrow button")
        wait("document.querySelector('.keyrow input').placeholder === 'Key added'")
        click("#keep-keys")
        wait("document.querySelector('#keep-keys').ariaChecked === 'false'")
    finally:
        release.set()
    wait("document.querySelector('#toast').textContent.includes('for this session only')")
    assert saved == kept and ui.app.keys["openai"] == "synthetic-opted-out"
    cloud_off()
    click("#keep-keys")
    wait("document.querySelector('#keep-keys').ariaChecked === 'true'")

    # Deleting during a prompt disconnects now and removes the saved copy afterwards.
    started.clear()
    release.clear()
    try:
        cloud_on()
        ui.wait_event(started)
        ui.write(".keyrow input", "synthetic-deleted")
        click(".keyrow button")
        wait("document.querySelector('.keyrow input').placeholder === 'Key added'")
        js("document.querySelector('#device-delete-openai').click()")
        click("#dialogactions .danger")
        wait("document.querySelector('.keyrow input').placeholder !== 'Key added'")
        assert "openai" not in ui.app.keys and saved == kept
    finally:
        release.set()
    wait("document.querySelector('#toast').textContent.includes('No OpenAI key is saved')")
    assert "openai" not in ui.app.keys
    assert [records[account] for account in saved] == ["anthropic"]
    ui.write(".keyrow input", "synthetic-newer-value")
    click(".keyrow button")
    wait("document.querySelector('#toast').textContent.includes('Key saved in')")

    # A refused prompt explains itself and leaves the session usable.
    def refuse(action, account, secret):
        raise OSError("synthetic failure")

    ui.app.credentials._call = refuse
    ui.write(".keyrow input", "synthetic-unsaved-value")
    click(".keyrow button")
    wait("document.querySelector('#toast').textContent.includes('for this session only')")
    assert ui.app.keys["openai"] == "synthetic-unsaved-value"
    cloud_off()
    cloud_on()
    wait("document.querySelector('#toast').textContent.includes('Could not load the saved key')")
    assert not ui.app.keys
    ui.app.credentials._call = credential
    cloud_off()
    cloud_on()
    wait("document.querySelectorAll('.keyrow button.icon').length === 2")

    # Removing a kept key asks first, then deletes the saved copy too.
    js("document.querySelector('.keyrow button.icon').focus()")
    click("#privacyPage [aria-label='Delete saved key']")
    click("#dialogactions .secondary")
    assert len(saved) == 2 and "openai" in ui.app.keys
    click("#privacyPage [aria-label='Delete saved key']")
    click("#dialogactions .danger")
    wait("document.querySelectorAll('.keyrow button.icon').length === 1")
    wait("document.activeElement === document.querySelector('.keyrow input')")
    wait("document.querySelector('#toast').textContent.includes('No OpenAI key is saved')")
    assert [records[account] for account in saved] == ["anthropic"]
    cloud_off()
    cloud_on()
    wait("document.querySelectorAll('.keyrow button.icon').length === 1")
    assert ui.app.keys == {"anthropic": second}
    for path in ui.root.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            assert not any(value.encode() in data for value in (first, second))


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
            if account not in saved:
                raise KeyNotSaved()
            return saved[account]
        if action == "delete":
            if account not in saved:
                raise KeyNotSaved()
            del saved[account]

    # No real OS credential service or internet requests.
    ui.app.credentials.name = "Simulated credential service"
    ui.app.credentials._call = credential
    if js("!!document.getElementById('rail')"):
        click("#rail [data-screen=chat]")
    click("#privacy")
    permission_focus(ui)
    # Turning Cloud APIs on looks for kept keys. This run starts with none.
    assert set(calls) == {"load"} and not ui.app.keys
    assert js("document.querySelector('#keep-keys').ariaChecked === 'true'")
    # With the switch off, saving and loading stay separate, explicit steps.
    click("#keep-keys")
    wait("document.querySelector('#keep-keys').ariaChecked === 'false'")
    calls.clear()
    write(".keyrow input", synthetic)
    js("document.querySelectorAll('.keyrow input')[1].value = 'unsent-second-provider'")
    js("document.querySelector('.keyrow button').focus()")
    click(".keyrow button")
    wait("document.querySelector('.keyrow input').placeholder.includes('added')")
    assert not calls and not saved
    assert js("document.activeElement === document.querySelector('.keyrow button')")
    assert js("document.querySelectorAll('.keyrow input')[1].value === 'unsent-second-provider'")
    click("#device-keys-openai summary")
    js("document.querySelector('#device-save-openai').focus()")
    click("#device-save-openai")
    click("#dialogactions .secondary")
    wait("document.activeElement.id === 'device-save-openai'")
    assert not calls
    click("#device-save-openai")
    click("#dialogactions .primary")
    wait("document.querySelector('#toast').textContent.includes('Key saved in')")
    assert calls == ["save"] and list(saved.values()) == [synthetic.encode()]
    assert js("document.activeElement.id === 'device-save-openai'")
    js("document.querySelector('.keyrow button.icon').focus()")
    click("#privacyPage [aria-label='Remove session key']")
    wait("!document.querySelector('#cloud-options-openai')")
    assert not ui.app.keys and saved
    assert js("document.activeElement === document.querySelector('.keyrow input')")
    assert js("document.getElementById('device-keys-openai').open")
    assert js("document.getElementById('device-save-openai').disabled")
    js("document.querySelector('#device-load-openai').focus()")
    click("#device-load-openai")
    click("#dialogactions .primary")
    wait("document.querySelector('#cloud-options-openai')")
    assert calls == ["save", "load"] and ui.app.keys["openai"] == synthetic
    assert js("document.activeElement.id === 'device-load-openai'")
    assert js("document.querySelectorAll('.keyrow input')[1].value === 'unsent-second-provider'")
    assert synthetic not in js("document.body.innerText")
    assert js(
        "Array.from(document.querySelectorAll('input')).every(x=>!x.value.includes('synthetic-session'))"
    )

    click("#cloud-features summary")
    assert not js("!!document.querySelector('#feature-linked')")
    with hold_reply(ui, "cloud-feature") as ready:
        click("#feature-chat")
        ui.wait_event(ready)
        js("document.querySelector('.keyrow input').focus()")
    wait("document.querySelector('#feature-chat').innerText==='Ask first'")
    assert js("document.activeElement === document.querySelector('.keyrow input')")
    assert js("document.getElementById('cloud-features').open")
    js("document.querySelector('#feature-chat').focus()")
    click("#feature-chat")
    click("#dialogactions .secondary")
    wait("document.activeElement.id === 'feature-chat'")
    assert js("document.querySelector('#feature-chat').innerText==='Ask first'")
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
    js("document.querySelector('#feature-chat').focus()")
    click("#feature-chat")
    click("#dialogactions .primary")
    wait("document.querySelector('#feature-chat').innerText==='Block'")
    assert js("document.activeElement.id === 'feature-chat'")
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
    # The key disconnects first. The saved copy goes once the store answers.
    wait("document.querySelector('#toast').textContent.includes('No OpenAI key is saved')")
    assert calls == ["save", "load", "delete"]
    assert not saved and not ui.app.keys
    kept_keys(ui, saved, calls, credential)


if __name__ == "__main__":
    with desktop_case(capture_dir=Path(sys.argv[1]) if len(sys.argv) > 1 else None) as ui:
        exercise(ui)
    print("Scoped reviews, local redactions, OS key controls and request monitor passed.")
