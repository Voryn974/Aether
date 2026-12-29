"""Exercise the native checkpoint picker in a temporary desktop profile."""

import sys
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QFileDialog

from aether import models
from tests.desktop_case import desktop_case
from tests.test_checkpoint_import import checkpoint


def run():
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    hw = models.ModelHub.hardware
    with (
        patch.object(models.ModelHub, "hardware", lambda self: {**hw(self), "sd_cli": True}),
        patch.object(models, "_open") as network,
        desktop_case(capture_dir=output) as ui,
    ):
        source = ui.root.resolve() / "Illustration SDXL.safetensors"
        original = checkpoint("sdxl")
        source.write_bytes(original)
        ui.click("#models")
        ui.wait("document.querySelector('#library .model')")
        with patch.object(QFileDialog, "getOpenFileName", return_value=("", "")) as picker:
            ui.by_text("Import checkpoint")
            ui.wait("document.querySelector('#dialog').open")
            ui.capture("consent")
            picker.assert_not_called()
            ui.by_text("Cancel")
            picker.assert_not_called()
            ui.by_text("Import checkpoint")
            ui.by_text("Choose file to copy")
            ui.wait("!document.querySelector('#library .meter')")
            picker.assert_called_once()
            assert not ui.app.hub.inventory()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(source), "")):
            ui.by_text("Import checkpoint")
            ui.by_text("Choose file to copy")
            ui.wait("document.querySelector('#library').textContent.includes('Local import')")
        assert not ui.app.downloads
        ui.click("#library details summary")
        ui.wait("document.querySelector('#library').innerText.includes('Copied to this library')")
        assert "SDXL" in ui.js("document.querySelector('#library').innerText")
        ui.check_size()
        ui.capture("installed")
        ui.by_text("Use in studio")
        ui.wait("document.querySelector('.studioform select')?.value === 'diffusion'")
        ui.wait("document.querySelector('.studioform').textContent.includes('Illustration SDXL')")
        ui.click("#models")
        ui.by_text("Installed (1)")
        ui.click("[aria-label='Remove file']")
        ui.wait("document.querySelector('#dialog').innerText.includes('original file')")
        ui.by_text("Remove")
        ui.wait("document.querySelector('#library').textContent.includes('No installed models')")
        assert source.read_bytes() == original
        assert not ui.app.hub.inventory()
        network.assert_not_called()


if __name__ == "__main__":
    run()
