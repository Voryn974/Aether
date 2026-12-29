"""Check that one local help panel follows the model menu, library and media views."""

import sys
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from aether import models
from aether.genio import Call
from tests.desktop_case import desktop_case
from tests.instructions_smoke import choose


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    with (
        patch.object(models, "_open", side_effect=AssertionError("Unexpected lookup")) as hub,
        patch.object(Call, "send", side_effect=AssertionError("Unexpected API request")) as service,
        desktop_case(capture_dir=path) as ui,
    ):
        wait, click, js = ui.wait, ui.click, ui.js

        def check(title):
            wait(f"document.querySelector('#tips-body h3')?.innerText === '{title}'")
            assert js("document.querySelectorAll('#tips-panel').length") == 1
            assert js("document.querySelector('#tips-panel').offsetHeight > 0")
            assert js(
                "document.querySelector('#tips-body').scrollWidth <= document.querySelector('#tips-body').clientWidth+1"
            )
            ui.check_size()

        def key(code):
            QTest.keyClick(ui.window.focusProxy(), code)

        ui.window.activateWindow()
        ui.window.setFocus()
        if js("!!document.getElementById('rail')"):
            click("#rail [data-screen=chat]")
        assert js("document.querySelector('#tips-panel').hidden")
        ui.write("#prompt", "private draft data that should never appear in help")
        key(Qt.Key_F1)
        check("Add a local chat model")
        assert not js("document.querySelector('#tips-body').innerText.includes('private draft')")
        ui.write("#prompt", "")
        ui.capture("assistant")
        for width in (1840, 1430, 1379, 1100, 825, 720, 1380):
            ui.window.resize(width, 900)
            wait(f"innerWidth === {width}")
            check("Add a local chat model")
        ui.write("#prompt", "private draft data that should never appear in help")
        click("#topmodel")
        click('#dialogactions [aria-controls="tips-panel"]')
        wait("document.querySelector('#dialogbody #tips-panel')")
        check("Add a local chat model")
        ui.capture("picker")
        click("#tips-close")
        wait("document.querySelector('#tips-host #tips-panel')")
        assert js("document.querySelector('#dialog').open")
        click('#dialogactions [aria-controls="tips-panel"]')
        click("#close")
        wait("document.querySelector('#tips-host #tips-panel')")
        assert js("document.querySelector('#prompt').value.startsWith('private draft')")
        click("#sidebar [data-appearance]")
        wait("document.querySelector('#appearance').open")
        key(Qt.Key_F1)
        wait("document.querySelector('.look-body #tips-panel')")
        for mode in ("light", "dark", "semi", "transparent"):
            click(f'#modes [data-mode="{mode}"]')
            wait(f"document.documentElement.dataset.mode === '{mode}'")
            check("Customize your workspace")
        key(Qt.Key_Escape)
        wait("document.querySelector('#tips-host #tips-panel')")
        assert js("document.querySelector('#appearance').open")
        key(Qt.Key_Escape)
        wait("!document.querySelector('#appearance').open")
        check("Add a local chat model")
        click("#guide")
        click('#dialogactions [aria-controls="tips-panel"]')
        check("Get started with Aether")
        ui.by_text("What’s new")
        wait("document.querySelector('#tips-host #tips-panel')")
        click("#close")
        check("Add a local chat model")
        click("#tips-body .tips-actions button")
        wait("document.body.dataset.page==='library'")
        check("Add a local chat model")
        ui.by_text("File sets")
        check("Install a file set")
        click(".setup-choice input")
        wait("document.querySelector('#tips-body').textContent.includes('Selected')")
        click("#tips-body .tips-actions button")
        check("Check this computer")
        click("#tips-body .tips-actions button")
        check("Install a file set")
        assert js("document.querySelector('.setup-choice input').checked")
        choose(ui, "[name=fileSet]", "zimage")
        wait("document.querySelector('#tips-body').textContent.includes('Z-Image Turbo')")
        click("#tips-body .tips-more > summary")
        wait("document.querySelector('#tips-body .tips-more').open")
        assert js(
            "document.querySelector('#tips-body').textContent.includes('qwen_3_4b.safetensors')"
        )
        ui.capture("file-sets")
        ui.by_text("LoRAs")
        check("Pick a matching LoRA")
        ui.by_text("Hardware")
        check("Check this computer")
        assert str(ui.app.hub.root) in js("document.querySelector('#tips-body').textContent")
        ui.by_text("Create studio")
        wait("document.querySelector('.studioform')")
        choose(ui, ".studioform select", "comfy")
        check("Connect ComfyUI")
        choose(ui, "[name=comfyService]", "desktop")
        wait("document.querySelector('#tips-body').innerText.includes(':8000')")
        click(".studioform .adapters > summary")
        check("Pick a matching LoRA")
        ui.by_text("Train LoRA")
        click('#dialogactions [aria-controls="tips-panel"]')
        check("Train a local LoRA")
        click("#close")
        check("Pick a matching LoRA")
        ui.by_text("Video")
        choose(ui, ".studioform select", "comfy")
        check("Generate video")
        ui.by_text("Get model files")
        check("Install a file set")
        assert js("document.querySelector('[name=fileSet]').value") == "video"
        ui.by_text("Create studio")
        ui.by_text("Speech")
        choose(ui, ".studioform select", "system")
        check("Generate speech")
        ui.by_text("Sound")
        choose(ui, ".studioform select", "comfy")
        check("Generate sound")
        ui.window.resize(740, 590)
        wait("innerWidth <= 740")
        check("Generate sound")
        ui.capture("compact")
        key(Qt.Key_Escape)
        wait("document.querySelector('#tips-panel').hidden")
        assert js("document.querySelector('#tips-toggle').getAttribute('aria-expanded')==='false'")
        hub.assert_not_called()
        service.assert_not_called()
    print("Contextual tips, picker reuse, file maps and local-only navigation passed.")


if __name__ == "__main__":
    main()
