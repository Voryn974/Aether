"""Exercise local LoRA setup, review, progress, import and cancellation in Qt."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QFileDialog

from aether.genio import Call
from tests.desktop_case import desktop_case
from tests.test_training import Trainer


def component(root, prefix):
    names = {
        "layer.lora_down.weight": {"dtype": "F16", "shape": [1, 2], "data_offsets": [0, 4]},
        "layer.lora_up.weight": {"dtype": "F16", "shape": [2, 1], "data_offsets": [4, 8]},
    }
    header = json.dumps(names).encode("ascii")
    path = root.resolve() / f"{prefix}_1_steps_00001_.safetensors"
    path.write_bytes(len(header).to_bytes(8, "little") + header + bytes(8))
    return path


def main():
    trainer = Trainer()
    done = trainer.status
    trainer.status = None
    capture_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    with (
        desktop_case(capture_dir=capture_dir) as ui,
        patch.object(Call, "send", side_effect=trainer.send) as send,
    ):
        click, by_text, wait, js = ui.click, ui.by_text, ui.wait, ui.js
        if js("!!document.getElementById('rail')"):
            click("#rail [data-screen=chat]")
        by_text("Create studio")
        click(".studioform .adapters > summary")
        by_text("Train LoRA")
        wait("document.querySelector('dialog.studio-train[open]')")
        send.assert_not_called()
        ui.capture("intro")
        by_text("Scan local trainer")
        wait("document.querySelector('.studio-train [name=caption]')")
        assert not trainer.jobs
        for key, value in (
            ("checkpoint", "landscapes.safetensors"),
            ("folder", "Spring"),
            ("name", "SkyStudy"),
            ("caption", "A pale blue sky with clouds"),
            ("resolution", "256"),
            ("steps", "1"),
            ("rank", "2"),
        ):
            ui.write(f".studio-train [name={key}]", value)
        ui.capture("settings")
        by_text("Rescan")
        wait("document.querySelector('.studio-train [name=caption]')")
        assert (
            js("document.querySelector('.studio-train [name=caption]').value")
            == "A pale blue sky with clouds"
        )
        by_text("Review training")
        wait("document.querySelector('.train-summary')")
        assert js("document.querySelector('#dialogactions .primary').disabled")
        assert js("document.querySelector('.train-summary').textContent.includes('input/Spring')")
        assert not trainer.jobs
        click(".train-rights input")
        by_text("Edit settings")
        by_text("Review training")
        assert js("document.querySelector('#dialogactions .primary').disabled")
        ui.window.resize(740, 590)
        wait("window.innerWidth <= 740")
        assert not js(
            "document.querySelector('#dialogbody').scrollWidth > document.querySelector('#dialogbody').clientWidth"
        )
        ui.check_size()
        ui.window.resize(1320, 870)
        click(".train-rights input")
        ui.capture("review")
        by_text("Start training")
        wait("document.querySelector('#dialogbody').textContent.includes('Waiting for ComfyUI')")
        assert len(trainer.jobs) == 1
        graph = trainer.jobs[0]
        assert graph["3"]["inputs"]["width"] == 256
        assert graph["5"]["inputs"]["steps"] == 1
        assert graph["5"]["inputs"]["rank"] == 2
        assert graph["5"]["inputs"]["training_dtype"] == "bf16"
        by_text("Hide")
        by_text("Train LoRA")
        wait("document.querySelector('#dialogtitle').textContent === 'Training LoRA'")
        trainer.status = done
        wait("document.querySelector('#dialogtitle').textContent === 'Training complete'")
        ui.capture("saved")
        assert len(trainer.jobs) == 1
        adapter = component(ui.root, graph["6"]["inputs"]["prefix"])
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(adapter), "")):
            by_text("Import LoRA…")
            wait("!document.getElementById('dialog').open")
        assert (ui.app.hub.root / "loras" / adapter.name).read_bytes() == adapter.read_bytes()
        assert not ui.app.cloud
        wait("document.querySelector('#toast').textContent.includes('LoRA imported')")
        if not js("document.querySelector('.studioform .adapters').open"):
            click(".studioform .adapters > summary")
        by_text("Train LoRA")
        by_text("Review training")
        click(".train-rights input")
        trainer.status = None
        by_text("Start training")
        wait("document.querySelector('#dialogbody').textContent.includes('Waiting for ComfyUI')")
        by_text("Cancel if queued")
        wait("document.querySelector('#dialogbody').textContent.includes('Monitoring stopped')")
        assert trainer.deleted == [{"delete": ["my-job"]}]
        assert len(trainer.jobs) == 2
        assert "interrupt" not in str(send.call_args_list)
        click("#close")
        click("#privacy")
        by_text("Clear session")
        click("#dialogactions .danger")
        wait("!document.querySelector('#studio').firstElementChild")
        by_text("Create studio")
        click(".studioform .adapters > summary")
        by_text("Train LoRA")
        by_text("Scan local trainer")
        wait("document.querySelector('.studio-train [name=caption]')")
        assert not js("document.querySelector('.studio-train [name=caption]').value")
        assert not js("document.querySelector('.studio-train [name=folder]').value")
        assert (ui.app.hub.root / "loras" / adapter.name).is_file()
    print("LoRA settings, review, consent, progress, import and pending cancellation passed.")


if __name__ == "__main__":
    main()
