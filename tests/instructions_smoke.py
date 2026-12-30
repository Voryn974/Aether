"""End-to-end response rules, model lists and effort, without real services."""

import json
import sys
import time
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from aether import generation

from .desktop_case import desktop_case
from .desktop_smoke import PNG


def choose(ui, selector, value):
    el = "document.querySelector(" + json.dumps(selector) + ")"
    ui.wait(el)
    ui.js(
        "{"
        + "const el="
        + el
        + "; el.value="
        + json.dumps(value)
        + "; el.dispatchEvent(new Event('change'));}"
    )
    assert ui.js(el + ".value") == value


def test_rules(ui):
    def rules():
        ui.click("#sidebar [data-screen=instructions]")
        ui.wait("document.querySelector('#instructions-text')")

    def check_status(status):
        ui.wait(
            "document.querySelector('#instructions .chip')?.textContent===" + json.dumps(status)
        )

    def generate(request, **_):
        sent.append(request)
        return (
            {"text": "Reviewed."}
            if request["mode"] == "chat"
            else {"data": PNG, "mime": "image/png"}
        )

    def send(text):
        ui.write("#prompt", text)
        ui.click("#send")
        ui.wait("document.querySelector('#dialog[open] pre')")
        return ui.js("document.querySelector('#dialog pre').textContent")

    def studio():
        ui.click("#sidebar [data-screen=studio]")
        ui.wait("document.querySelector('.studioform')", 30)
        choose(ui, ".studioform select", "openai")

    sent = []
    if ui.js("!!document.querySelector('#rail')"):
        ui.click("#rail [data-screen=chat]")
    handler = ui.window.handler
    stale = time.monotonic() - 600
    handler.last_activity = stale
    rules()
    check_status("Off")
    assert handler.last_activity == stale
    ui.js("document.querySelector('#instructions-text').focus()")
    QTest.keyClick(ui.window.focusProxy(), Qt.Key_Shift)
    for _ in range(25):
        if handler.last_activity > stale:
            break
        QTest.qWait(40)
    assert handler.last_activity > stale
    ui.by_text("Professional")
    ui.by_text("No emojis")
    ui.by_text("Concise")
    ui.by_text("Flag uncertainty")
    ui.by_text("Concise")
    custom = "Use professional language only.\nDo not use emojis.\nDistinguish confirmed facts from estimates and say when you are unsure."
    assert ui.js("document.querySelector('#instructions-text').value") == custom
    custom += "\nGive measurements in metric units."
    ui.write("#instructions-text", custom)
    ui.click("#instructions-save")
    check_status("All models")
    ui.check_size()
    ui.capture("custom-instructions")
    ui.window.resize(720, 580)
    QTest.qWait(120)
    ui.check_size()
    ui.window.resize(1380, 900)
    ui.write("#instructions-text", "Unsaved")
    ui.by_text("Discard edits")
    assert ui.js("document.querySelector('#instructions-text').value") == custom

    # Reload the actual renderer from the temporary profile.
    ui.js("document.documentElement.dataset.ready='reloading'")
    ui.window.reload()
    ui.wait("document.documentElement?.dataset.ready==='yes'", 45)
    if ui.js("!!document.querySelector('#rail')"):
        ui.click("#rail [data-screen=chat]")
    rules()
    check_status("All models")
    assert ui.js("document.querySelector('#instructions-text').value") == custom
    ui.app.dispatch("privacy", {"cloud": True})
    ui.app.dispatch("key", {"provider": "openai", "key": "placeholder"})
    ui.click("#privacy")
    ui.click("#cloud-options-openai summary")
    ui.write("#cloud-id-openai", "gpt-example")
    ui.js("document.querySelector('#cloud-id-openai').focus()")
    ui.by_text("Add model")
    ui.wait("document.querySelector('#cloud-options-openai option[value=\"gpt-example\"]')")
    assert ui.js("document.activeElement.id === 'cloud-id-openai'")
    assert ui.js("document.getElementById('cloud-options-openai').open")
    with patch.object(generation, "cloud_models", return_value=["gpt-second"]) as catalog:
        ui.write("#cloud-id-openai", "unsubmitted-model")
        ui.by_text("Refresh from provider")
        assert not catalog.called
        ui.click("#dialogactions .secondary")
        assert not catalog.called
        assert ui.js("document.activeElement.id === 'cloud-id-openai'")
        ui.by_text("Refresh from provider")
        ui.by_text("Refresh list")
        ui.wait("document.querySelector('#cloud-options-openai option[value=\"gpt-second\"]')")
        assert catalog.call_count == 1
        assert ui.js("document.activeElement.id === 'cloud-id-openai'")
        assert ui.js("document.activeElement.value === 'unsubmitted-model'")

    with (
        patch.object(generation, "generate", side_effect=generate),
        patch.object(generation, "discover", return_value=["offline"]),
    ):
        ui.click("#new")
        ui.click("#topmodel")
        choose(ui, '#dialog select[aria-label="OpenAI model"]', "gpt-example")
        ui.write("#dialog .effort-slider", "3")
        ui.by_text("Use model")
        ui.write("#prompt", "x" * 32767)
        ui.click("#send")
        ui.wait("document.querySelector('#toast').textContent.includes('Shorten')")
        assert ui.js("document.querySelector('#prompt').value.length") == 32767
        assert not sent
        prompt = send("Suggest a morning walk.")
        assert prompt.count(custom) == 1
        assert "high effort" in ui.js("document.querySelector('#dialogbody').textContent")
        assert not sent
        ui.by_text("Cancel")
        assert not sent
        assert send("Suggest a morning walk.") == prompt
        ui.by_text("Send once")
        ui.wait("document.querySelector('.prose')?.textContent==='Reviewed.'")
        assert sent[0]["model"] == "gpt-example" and sent[0]["options"] == {"effort": "high"}
        assert sent[0]["prompt"] == prompt
        assert custom not in ui.js("document.querySelector('#messages').textContent")

        rules()
        ui.click("#instructions-cloud")
        ui.click("#instructions-save")
        check_status("Local only")
        ui.click("#new")
        ui.click("#compare")
        ui.click("dialog .choice button")
        ui.wait('document.querySelector("dialog input[aria-label=Ollama]").checked')
        ui.click("#dialogactions .primary")
        assert send("Review the route.") == "Review the route."
        ui.by_text("Send once")
        ui.wait("document.querySelectorAll('.multi .prose').length===2")
        prompts = {r["provider"]: r["prompt"] for r in sent[1:]}
        assert prompts["openai"] == "Review the route."
        assert prompts["ollama"].count(custom) == 1
        rules()
        ui.click("#instructions-cloud")
        ui.click("#instructions-save")
        check_status("All models")
        studio()
        ui.write(".studioform textarea", "A morning walk")
        ui.click(".studioform .primary")
        ui.wait("document.querySelector('#dialog[open] pre')")
        assert ui.js("document.querySelector('#dialog pre').textContent") == "A morning walk"
        ui.by_text("Cancel")
        rules()
        ui.click("#instructions-creative")
        ui.click("#instructions-save")
        check_status("All models")
        studio()
        ui.click(".studioform .primary")
        ui.wait("document.querySelector('#dialog[open] pre')")
        prompt = ui.js("document.querySelector('#dialog pre').textContent")
        assert prompt.count(custom) == 1 and prompt.endswith("A morning walk")
        ui.by_text("Send once")
        ui.wait("document.querySelector('.display img')?.naturalWidth===1", 30)
        assert sent[-1]["prompt"] == prompt
        ui.by_text("Speech")
        choose(ui, ".studioform select", "openai")
        ui.write(".studioform textarea", "Read only this sentence.")
        ui.click(".studioform .primary")
        ui.wait("document.querySelector('#dialog[open] pre')")
        assert (
            ui.js("document.querySelector('#dialog pre').textContent") == "Read only this sentence."
        )
        ui.by_text("Cancel")

    rules()
    ui.click("#instructions-enabled")
    ui.click("#instructions-save")
    check_status("Off")
    assert not ui.js(
        "document.querySelector('#instructions .instruction-preview').textContent.includes('emojis')"
    )
    ui.by_text("Delete instructions")
    ui.click("#dialogactions .danger")
    ui.wait("document.querySelector('#instructions-text').value===''")
    assert not (ui.root / "profile" / "instructions.json").exists()
    handler.last_activity = time.monotonic() - 1801
    handler.maintain()
    ui.wait("document.querySelector('#scope').textContent==='Local only'")
    assert not ui.app.keys


if __name__ == "__main__":
    with desktop_case(capture_dir=Path(sys.argv[1]) if len(sys.argv) > 1 else None) as ui:
        test_rules(ui)
    print("Automatic instructions, consent, literal speech and shared cloud choices passed.")
