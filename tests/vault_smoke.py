"""Exercise the actual desktop bridge and Obsidian screens with disposable Markdown notes."""

import sys
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest

from aether import desktop, generation

from .desktop_case import desktop_case


def run(ui):
    root = ui.root / "Field notes"
    root.mkdir()
    notes = root / "Outside"
    notes.mkdir()
    (notes / "Day hike.md").write_text(
        "Take a short path. [[Packing]] #weekend\n<iframe>inert</iframe>", encoding="utf-8"
    )
    (root / "Packing.md").write_text("Bring water and a map. #gear", encoding="utf-8")
    (root / "Unrelated.md").write_text("Private gardening notes.", encoding="utf-8")
    output = root / "Reading.md"
    sent = []

    def reply(request, **kwargs):
        sent.append(request)
        return {"text": "Plan a short hike.\n~~~~\n![[example]]", "truncated": True}

    with (
        patch.object(
            desktop.QFileDialog, "getExistingDirectory", side_effect=["", str(root)]
        ) as pick,
        patch.object(
            desktop.QFileDialog,
            "getSaveFileName",
            side_effect=[("", ""), (str(root / "Packing.md"), ""), (str(output), "")],
        ) as save,
        patch.object(generation, "generate", side_effect=reply),
    ):
        if ui.js("!!document.querySelector('#rail')"):
            ui.click("#rail [data-screen=chat]")
        ui.click("#sidebar [data-screen=instructions]")
        ui.click(".instruction-presets button")
        ui.click(".instruction-presets button:nth-child(2)")
        ui.click("#instructions-save")
        ui.wait("document.querySelector('#instructions .chip').textContent==='All models'")
        ui.app.dispatch("privacy", {"cloud": True})
        ui.app.dispatch("key", {"provider": "openai", "key": "synthetic"})
        ui.app.dispatch("cloud-model-add", {"provider": "openai", "model": "gpt-example"})
        ui.click("#sidebar [data-screen=vault]")
        ui.click("#vault-connect")
        ui.click("#vault-connect")
        ui.wait("document.querySelector('.vault-body')?.textContent.includes('short path')")
        assert pick.call_count == 2 and pick.call_args.args[0] is ui.window
        assert not ui.js("!!document.querySelector('iframe')")
        ui.check_size()
        ui.capture("obsidian")
        ui.click(".vault-reading .vault-links:nth-last-child(2) button")
        ui.wait("document.querySelector('.vault-body').textContent.includes('Bring water')")
        ui.wait("document.querySelector('.vault-reading').textContent.includes('Backlinks')")
        ui.write("#vault-search", "#weekend")
        ui.wait("document.querySelectorAll('.vault-row').length===1")
        ui.click(".vault-row input")
        (notes / "Day hike.md").write_text(
            "Take a shorter walk. [[Packing]] #weekend", encoding="utf-8"
        )
        ui.click("#vault-refresh")
        ui.click("#vault-ask")
        ui.wait("document.querySelector('#write-model option[value=\"openai/gpt-example\"]')", 35)
        ui.js(
            "document.querySelector('#write-model').value='openai/gpt-example';document.querySelector('#write-model').dispatchEvent(new Event('change'))"
        )
        ui.write("#dialog .effort-slider", "3")
        ui.click("#write-go")
        ui.wait("document.querySelector('#dialogtitle').textContent==='Send to cloud?'")
        text = ui.js("document.querySelector('#dialogbody pre').textContent")
        assert "shorter walk" in text and "Bring water" not in text and "gardening" not in text
        assert text.count("Use professional language only.") == 1 and "Do not use emojis." in text
        assert not sent
        ui.by_text("Send once")
        ui.wait(
            "document.querySelector('.vault-answer')?.textContent.includes('Plan a short hike')"
        )
        assert ui.js("!!document.querySelector('.vault-answer .notice.truncated')")
        assert (
            len(sent) == 1
            and sent[0]["prompt"] == text
            and sent[0]["options"] == {"effort": "high"}
        )
        ui.by_text("Save to Obsidian")
        ui.click("#vault-save-file")
        ui.click("#vault-save-file")
        ui.wait("!document.querySelector('#dialog-status').hidden")
        assert (root / "Packing.md").read_text(encoding="utf-8").startswith("Bring water")
        ui.click("#vault-save-file")
        ui.wait("!document.querySelector('#dialog').open")
        assert save.call_count == 3 and save.call_args.args[0] is ui.window
        assert (
            output.read_text(encoding="utf-8")
            == "~~~~~text\nPlan a short hike.\n~~~~\n![[example]]\n~~~~~\n"
        )
        ui.write("#vault-search", "")
        ui.wait("document.querySelectorAll('.vault-row').length===4")
        ui.window.resize(720, 580)
        QTest.qWait(110)
        ui.check_size()
        for i in range(102):
            (root / f"Walk {i:03}.md").write_text(f"Example {i} of 102.", encoding="utf-8")
        ui.click("#vault-refresh")
        ui.by_text("Show more")
        ui.click(".vault-row:nth-child(101) button")
        ui.wait(
            "document.querySelector('.vault-row:nth-child(101) button')?.getAttribute('aria-pressed')==='true'"
        )
        ui.click("#vault-disconnect")
        ui.wait("document.querySelector('#vault-connect')")
        assert not ui.app.vault.sync()["connected"]
        assert not ui.js("document.querySelector('#vault').textContent.includes('Bring water')")


if __name__ == "__main__":
    with desktop_case(capture_dir=Path(sys.argv[1]) if len(sys.argv) > 1 else None) as ui:
        run(ui)
    print("Obsidian desktop checks passed.")
