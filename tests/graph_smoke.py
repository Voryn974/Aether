"""Connect a disposable local vault, explore it and review an append in Qt."""

import sys
import time
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest

from aether import desktop, generation

from .desktop_case import desktop_case


def make_vault(root):
    notes = {
        "Projects/Alpine field guide": "Three days above the tree line.\n\nMap the ridge, record the dawn chorus and photograph the valley at first light.\n\n[[Ridge walk]] · [[Trail map]] · [[Blue hour]] · [[Field audio]] · [[Packing list]]\n\n#mountains #fieldwork",
        "Projects/Camera kit": "Check the battery for [[Photo essay]].",
        "Projects/Packing list": "Water, spare layers and the [[Camera kit]].",
        "Projects/Field audio": "Pair each recording with [[Trail map]] and [[Bird calls]].",
        "Projects/Notebook": "A spare notebook.",
        "Routes/Ridge walk": "Start before [[First light]]. Follow the [[Trail map]] and turn at [[Glacier lake]].",
        "Routes/Trail map": "Meet at [[Glacier lake]], then [[Tree line]].",
        "Routes/Glacier lake": "Notice [[Reflections]] from the north shore.",
        "Routes/Summit": "Follow the [[Ridge walk]] to the top.",
        "Routes/Return": "Follow the path from [[Summit]].",
        "Light/Blue hour": "Look for [[Reflections]] and shapes at [[First light]].",
        "Light/Photo essay": "Mix close details with [[Blue hour]] landscapes. See [[Alpine field guide]].",
        "Light/Reflections": "Try a lake before the breeze picks up.",
        "Light/First light": "Scouting for [[Photo essay]].",
        "Ecology/Tree line": "Look for [[Wildflowers]] and changing [[Pine forest]] canopy.",
        "Ecology/Pine forest": "Where do [[Bird calls]] overlap? [[Wildflowers]]",
        "Ecology/Bird calls": "Listen near [[Tree line]] before [[First light]].",
        "Ecology/Wildflowers": "Collect a photo of each species.",
        "Ecology/Birds of prey": "Photograph near [[Summit]] before [[First light]].",
    }
    for name, text in notes.items():
        path = root / (name + ".md")
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(text.encode())
    return root / "Projects/Alpine field guide.md"


def run(ui):
    root = ui.root / "Expedition journal"
    source = make_vault(root)
    original = source.read_bytes()

    def capture(name):
        for _ in range(6):
            QTest.qWait(50)
            time.sleep(0.085)
        ui.capture(name)

    def find(q):
        ui.write("#graph-search", q)
        ui.click("button.graph-match")

    def depth(value):
        ui.js(
            "{const el=document.querySelector('#graph-depth');el.value='"
            + str(value)
            + "';el.dispatchEvent(new Event('change'))}"
        )

    def total():
        return int(ui.js("document.querySelector('.graph-tally').textContent.split(' ')[0]"))

    def link_to(q):
        ui.click("#graph-link")
        ui.wait("!document.querySelector('.graph-connecting').hidden")
        find(q)
        ui.wait("document.querySelector('dialog[open] #vault-link-markup')")

    with (
        patch.object(desktop.QFileDialog, "getExistingDirectory", return_value=str(root)) as pick,
        patch.object(
            generation, "generate", side_effect=AssertionError("Browsing must stay local")
        ) as ai,
    ):
        if ui.js("!!document.querySelector('#rail')"):
            ui.click("#rail [data-screen=chat]")
        ui.click("#sidebar [data-screen=vault]")
        ui.click("#vault-example")
        ui.wait("document.querySelector('.graph-canvas')?.width>300")
        find("Pine forest")
        ui.wait("document.querySelector('.vault-example p')?.textContent.includes('canopy')")
        assert not pick.called and not ui.app.vault.sync()["connected"]
        ui.click("#vault-example")
        ui.click("#vault-connect")
        ui.wait("document.querySelector('.vault-body')?.textContent.includes('Three days')")
        ui.click("#vault-views button:nth-child(2)")
        ui.wait("document.querySelector('.graph-canvas')?.width>300")
        ui.wait("document.querySelector('.vault-reading h2')?.textContent==='Alpine field guide'")
        assert total() == 19
        ui.check_size()
        QTest.qWait(350)
        capture("obsidian-graph")
        ui.click(".vault-reference")
        ui.wait("document.querySelector('.vault-reading h2')?.textContent==='Ridge walk'")
        ui.click(".vault-links:nth-last-child(2) button")
        ui.wait("document.querySelector('.vault-reading h2')?.textContent==='Alpine field guide'")
        ui.click("#graph-expand")
        ui.wait("document.querySelector('.graph-wide')")
        ui.js(
            "document.querySelector('.graph-canvas').dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))"
        )
        ui.wait("!document.querySelector('.graph-wide')")
        ui.click("#graph-linked")
        assert total() == 18
        ui.click("#graph-linked")
        depth(1)
        assert total() == 7
        depth(2)
        assert 7 < total() < 19
        depth(0)
        ui.click("button[aria-label='Zoom in']")
        ui.wait("document.querySelector('.graph-zoom')?.textContent==='125%'")
        ui.click(".graph-zoom")
        ui.wait("document.querySelector('.graph-zoom')?.textContent==='100%'")
        ui.click("#graph-include")
        assert ui.js("document.querySelector('#vault-ask')?.textContent==='Ask about 1 note'")
        find("#mountains")
        ui.wait("document.querySelector('.vault-reading h2')?.textContent==='Alpine field guide'")
        find("glacier")
        ui.wait("document.querySelector('.vault-reading h2')?.textContent==='Glacier lake'")
        ui.click("#graph-include")
        assert ui.js("document.querySelectorAll('.vault-picks button').length===2")
        ui.click(".vault-picks button")
        ui.by_text("Clear selection")
        find("Alpine field")
        ui.wait("document.querySelector('.vault-reading h2')?.textContent==='Alpine field guide'")
        link_to("Wildflowers")
        assert (
            ui.js("document.querySelector('#vault-link-markup').textContent")
            == "[[Ecology/Wildflowers]]"
        )
        capture("review-link")
        ui.by_text("Cancel")
        assert source.read_bytes() == original and not list(source.parent.glob("*.bak"))
        link_to("Wildflowers")
        ui.click("#vault-link-save")
        ui.wait("!document.querySelector('#dialog').open")
        ui.wait(
            "document.querySelector('.vault-body').textContent.includes('[[Ecology/Wildflowers]]')"
        )
        changed = original + b"\n\n[[Ecology/Wildflowers]]\n"
        assert source.read_bytes() == changed
        backups = list(source.parent.glob("*.bak"))
        assert len(backups) == 1 and backups[0].read_bytes() == original
        depth(1)
        assert total() == 8
        depth(0)
        link_to("Wildflowers")
        assert ui.js(
            "document.querySelector('#dialogtitle').textContent==='Already linked' && !document.querySelector('#vault-link-save')"
        )
        ui.by_text("Close")
        find("Wildflowers")
        ui.wait("document.querySelector('.vault-reading h2')?.textContent==='Wildflowers'")
        ui.wait(
            "document.querySelector('.vault-reading').textContent.includes('Alpine field guide')"
        )
        ui.window.resize(720, 580)
        QTest.qWait(130)
        ui.check_size()
        capture("narrow-graph")
        ui.click("#vault-views button:first-child")
        ui.wait("!document.querySelector('.graph-canvas')")
        ui.by_text("Link note")
        ui.write("#vault-link-search", "Notebook")
        ui.click(".vault-choices button")
        ui.wait("document.querySelector('#vault-link-save')")
        other = root / "Projects/Notebook.md"
        other.write_bytes(b"Edited elsewhere")
        ui.click("#vault-link-save")
        ui.wait("!document.querySelector('#dialog-status').hidden")
        assert not ui.js("!!document.querySelector('#vault-link-save')")
        assert (root / "Ecology/Wildflowers.md").read_bytes() == b"Collect a photo of each species."
        assert other.read_bytes() == b"Edited elsewhere"
        assert list(root.rglob("*.bak")) == backups
        ui.by_text("Cancel")
        # Restoring from the backup in this disposable vault removes the backlink.
        source.write_bytes(backups[0].read_bytes())
        ui.click("#vault-refresh")
        ui.wait(
            "!document.querySelector('.vault-reading')?.textContent.includes('Alpine field guide')"
        )
        # The graph and all draft destinations use the same temporary vault.
        for page, button, target in [
            ("chat", "#chat-note", "#prompt"),
            ("committee", "#cm-note", "#cm-prompt"),
            ("agents", "#ag-context-note", "#ag-task"),
        ]:
            ui.click(f"#sidebar [data-screen={page}]")
            if page == "agents":
                ui.wait("document.querySelector('.ag-orb')")
                if not ui.js("!!document.querySelector('#ag-task')"):
                    ui.click(".ag-orb")
            ui.wait(f"document.querySelector('{target}')")
            ui.write(target, "My original draft")
            ui.click(button)
            ui.wait("document.querySelector('.vault-choices button')")
            ui.write("#dialogbody input[type=search]", "Glacier lake")
            ui.wait(
                "document.querySelector('.vault-choices button strong')?.textContent==='Glacier lake'"
            )
            ui.click(".vault-choices button")
            ui.wait("document.querySelector('#dialogbody textarea')")
            ui.write("#dialogbody textarea", "Only this chosen excerpt.")
            ui.by_text("Add to draft")
            ui.wait("!document.querySelector('dialog').open")
            draft = ui.js(f"document.querySelector('{target}').value")
            assert draft.startswith("My original draft")
            assert "Glacier lake" in draft and "Only this chosen excerpt." in draft
            assert "Reflections" not in draft and "Three days" not in draft
        ui.click("#sidebar [data-screen=vault]")
        ui.wait("document.querySelector('#vault-disconnect')")
        ui.click("#vault-disconnect")
        ui.wait("document.querySelector('#vault-connect')")
        assert not ui.app.vault.sync()["connected"]
        assert not ai.called


if __name__ == "__main__":
    with desktop_case(capture_dir=Path(sys.argv[1]) if len(sys.argv) > 1 else None) as ui:
        run(ui)
    print("Graph, context selection, link review, stale edit and backup checks passed.")
