"""Check session-only gallery, comparison and reusable protected settings in Qt."""

import sys
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest

from aether import generation
from aether.desktop import UI
from aether.genio import Call
from tests.desktop_case import desktop_case
from tests.image_edit_smoke import LIBRARY, generate
from tests.instructions_smoke import choose


def capture(ui, name):
    QTest.qWait(750)
    ui.capture(name)


def render(ui, prompt, count):
    ui.write("#studio-prompt", prompt)
    assert prompt in generate(ui)
    ui.click("#dialogactions .primary")
    ui.wait(
        f"document.querySelector('.gallery-tools')?.textContent.includes('Gallery ({count})') && !document.querySelector('.meter')",
        20,
    )


def main(folder=None):
    other = Path(__file__).resolve().parents[1] / "docs/screenshots/local-render.png"
    images = [UI / "alpine.png", other if other.is_file() else UI / "alpine.png"]
    with (
        desktop_case(capture_dir=folder, isolated=True) as ui,
        patch.object(generation, "comfy_components", return_value=LIBRARY),
        patch.object(
            generation,
            "generate",
            side_effect=[{"mime": "image/png", "data": f.read_bytes()} for f in images],
        ) as sent,
        patch.object(
            Call, "send", side_effect=AssertionError("unexpected service request")
        ) as external,
    ):
        if ui.js("!!document.getElementById('rail')"):
            ui.click("#rail [data-screen=chat]")
        ui.by_text("Create studio")
        choose(ui, ".studioform select", "comfy")
        ui.by_text("Connect ComfyUI")
        ui.wait("document.querySelector('.scan select')?.value==='landscape.safetensors'")
        render(ui, "Alpine lake at dusk", 1)
        ui.by_text("Save preset")
        ui.wait("document.querySelector('#preset-name')")
        ui.write("#preset-name", "Dusk")
        assert not ui.js("document.querySelector('#preset-text').checked")
        ui.click("#dialogactions .primary")
        ui.wait("!document.querySelector('#dialog[open]')")
        data = ui.app.dispatch("image-presets", {})
        assert data["items"][0]["raw"] is None and not data["protected"]
        assert "workflow" not in data["items"][0]["settings"]
        render(ui, "Morning light over the lake", 2)
        ui.click(".studio-take-actions .gallery-heart")
        ui.by_text("Compare")
        ui.wait("document.querySelectorAll('.gallery-grid .gallery-cell').length===2")
        ui.write("#gallery-search", "ALPINE")
        assert ui.js("document.querySelectorAll('.gallery-cell').length") == 1
        ui.write("#gallery-search", "")
        ui.by_text("Favorites")
        assert ui.js("document.querySelectorAll('.gallery-cell').length") == 1
        ui.by_text("Favorites")
        ui.click('[aria-label="Compare Image · Take 1"]')
        capture(ui, "gallery")
        ui.by_text("Compare images")
        ui.wait(
            "document.querySelectorAll('.gallery-stage img').length===2 && [...document.querySelectorAll('.gallery-stage img')].every(img=>img.naturalWidth>0)"
        )
        capture(ui, "compare")
        ui.by_text("Wipe")
        ui.write(".gallery-divider input", "33")
        ui.by_text("Swap sides")
        assert (
            ui.js("document.querySelector('.gallery-stage').style.getPropertyValue('--reveal')")
            == "33%"
        )
        capture(ui, "wipe")
        ui.click("#close")
        ui.by_text("Presets")
        ui.wait("document.querySelector('.preset-item')")
        ui.by_text("Apply")
        assert (
            ui.js("document.querySelector('#studio-prompt').value") == "Morning light over the lake"
        )
        ui.by_text("Presets")
        ui.wait("document.querySelector('.preset-item')")
        ui.click("#close")
        ui.by_text("Workflow JSON")
        ui.wait("document.querySelector('#dialog textarea')")
        ui.js("""{
          const editor=document.querySelector('#dialog textarea');
          const graph=JSON.parse(editor.value);
          graph['3'].inputs.text='Draft workflow';
          editor.value=JSON.stringify(graph);
        }""")
        ui.by_text("Apply workflow")
        ui.by_text("Presets")
        ui.wait("document.querySelector('.preset-item')")
        ui.by_text("Apply")
        ui.wait(
            "document.querySelector('#dialogtitle').textContent.includes('Replace your custom workflow')"
        )
        ui.by_text("Cancel")
        ui.by_text("Workflow JSON")
        ui.wait("document.querySelector('#dialog textarea')?.value.includes('Draft workflow')")
        ui.click("#close")
        ui.by_text("Presets")
        ui.click('[aria-label="Delete preset Dusk"]')
        ui.click("#dialogactions .danger")
        ui.wait("!document.querySelector('#dialog[open]')")
        assert not ui.app.dispatch("image-presets", {})["items"]
        ui.by_text("Gallery (2)")
        ui.click('[aria-label="Discard Image · Take 1"]')
        ui.click("#dialogactions .danger")
        ui.wait("document.querySelectorAll('.gallery-cell').length===1")
        ui.click("#close")
        assert sent.call_count == 2
        external.assert_not_called()
    print("Gallery filters, favorites, two comparison modes, preset privacy and deletion passed.")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
