"""Exercise approvals, timing display and cancellation through the Qt bridge."""

import threading
import time
from contextlib import nullcontext
from unittest.mock import patch

from aether import diffusion, models, render_devices
from aether.genio import Call
from tests.desktop_case import desktop_case
from tests.instructions_smoke import choose
from tests.studio_smoke import CHECKPOINT, CPU, GPU, PNG_OUTPUT

CARD = {**GPU, "id": render_devices._device_id("vulkan0", "Test renderer")}
NATIVE = {
    "devices": [CPU, CARD],
    "checkpoints": [
        {"id": CHECKPOINT["id"], "label": CHECKPOINT["file"], "family": "sd15"},
    ],
    "loras": [],
    "vae": [],
}


def main():
    active = threading.Event()
    cancelled = threading.Event()

    def delayed(executable, checkpoint, prompt, settings, report, stopped):
        active.set()
        timeout = time.monotonic() + 10
        while time.monotonic() < timeout and not stopped():
            time.sleep(0.01)
        if stopped():
            cancelled.set()
        return PNG_OUTPUT

    hardware = models.ModelHub.hardware
    with (
        patch.object(Call, "send", side_effect=AssertionError("Network access")) as network,
        patch.object(models, "_open", side_effect=AssertionError("Hub access")) as hub,
        patch.object(models.ModelHub, "hardware", lambda self: {**hardware(self), "sd_cli": True}),
        patch.object(models.ModelHub, "inventory", return_value=[CHECKPOINT]),
        patch.object(models.ModelHub, "image_components", return_value=NATIVE) as scan,
        patch.object(models.ModelHub, "image_model", return_value=nullcontext((None, None))),
        patch.object(diffusion, "generate", return_value=PNG_OUTPUT) as render,
        desktop_case(isolated=True) as ui,
    ):
        if ui.js("!!document.getElementById('rail')"):
            ui.click("#rail [data-screen=chat]")
        ui.click("#models")
        ui.by_text("Hardware")
        ui.wait("document.getElementById('library').innerText.includes('Check render speed')")
        scan.assert_not_called()
        ui.by_text("Check render speed")
        choose(ui, "[name=checkSize]", "384")
        render.assert_not_called()
        ui.by_text("Run local check")
        ui.wait("document.getElementById('dialogbody').innerText.includes('Render completed')")
        render.assert_called_once()
        assert render.call_args.args[3]["device"] == "cpu"
        assert render.call_args.args[3]["width"] == 384
        ui.click("#close")
        ui.by_text("Create studio")
        ui.wait("document.querySelector('.studioform')")
        ui.write(".studioform textarea", "Private draft")
        ui.by_text("Check render speed")
        choose(ui, "[name=checkSize]", "384")
        choose(ui, "[name=checkDevice]", CARD["id"])
        assert ui.js("document.querySelector('[name=checkModel]').disabled")
        assert "Render completed" not in ui.js("document.querySelector('#dialogbody').innerText")
        render.assert_called_once()
        ui.by_text("Run local check")
        ui.wait("document.getElementById('dialogbody').innerText.includes('Shortest check')")
        assert render.call_count == 2
        _, _, prompt, settings, *_ = render.call_args.args
        assert "Private draft" not in prompt and prompt in ui.js(
            "document.querySelector('#dialogbody').innerText"
        )
        assert settings["device"] == CARD["id"] and settings["width"] == settings["height"] == 384
        assert "effective steps/s" in ui.js("document.querySelector('#dialogbody').innerText")
        ui.window.resize(790, 670)
        ui.check_size()
        ui.by_text("Use this device and size")
        ui.wait("!document.querySelector('dialog').open")
        assert ui.js("document.querySelector('[name=device]').value") == CARD["id"]
        assert ui.js("document.querySelector('[name=width]').value") == "384"
        assert ui.js("document.querySelector('.studioform textarea').value") == "Private draft"
        assert not ui.js("document.querySelector('.display img')")
        ui.check_size()

        render.side_effect = delayed
        ui.by_text("Check render speed")
        choose(ui, "[name=checkSize]", "512")
        ui.by_text("Run local check")
        ui.wait_event(active)
        ui.by_text("Hide")
        ui.wait("!document.querySelector('dialog').open")
        ui.by_text("Check render speed")
        ui.by_text("Cancel check")
        ui.wait_event(cancelled)
        ui.wait("document.getElementById('dialogbody').innerText.includes('Check cancelled')")
        assert "Render completed" not in ui.js("document.querySelector('#dialogbody').innerText")
        assert not ui.app.jobs.tasks
        network.assert_not_called()
        hub.assert_not_called()
    print("Local render checks, comparison, settings transfer and cancellation passed.")


if __name__ == "__main__":
    main()
