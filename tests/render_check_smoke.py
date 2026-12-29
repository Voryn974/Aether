"""Exercise approvals, timing display and cancellation through the Qt bridge."""

import threading
import time
from contextlib import contextmanager, nullcontext
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog

from aether import diffusion, models, render_devices
from aether.genio import Call
from tests.accessibility_smoke import key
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
CHECK_BUTTON = """[...document.querySelectorAll('#library button')]
    .find(b => b.textContent.trim() === 'Check render speed')"""


@contextmanager
def hold_reply(ui, action, fail=False):
    """Delay a real bridge reply without holding the workspace lock."""
    ready, release = threading.Event(), threading.Event()
    dispatch = ui.app.dispatch

    def delayed(name, payload):
        result = dispatch(name, payload)
        if name == action and not ready.is_set():
            ready.set()
            assert release.wait(15)
            if fail:
                raise ValueError("Delayed scan failure")
        return result

    with patch.object(ui.app, "dispatch", delayed):
        try:
            yield ready
        finally:
            release.set()


def hardware_scan(ui, scan, dismiss=None):
    """A background refresh replaces the clicked button before the scan returns."""
    before = scan.call_count
    with hold_reply(ui, "image-components", fail=dismiss == "retry") as scanned:
        with hold_reply(ui, "library") as loaded:
            ui.click("#models")
            ui.wait_event(loaded)
            ui.by_text("Hardware")
            ui.wait(CHECK_BUTTON)
            assert scan.call_count == before
            # Observe the real click promise, including replies ignored after dismissal.
            ui.js(f"""{{
                const button = window.checkOpener = {CHECK_BUTTON};
                const run = button.onclick;
                window.scanDone = false;
                button.onclick = event => run.call(button, event).finally(() => window.scanDone = true);
                button.focus();
            }}""")
            ui.by_text("Check render speed")
            ui.wait_event(scanned)
            if dismiss == "early":
                ui.wait("document.querySelector('#dialog[open] #dialogbody [role=status]')")
                key(ui, Qt.Key_Escape)
                ui.wait(
                    "document.activeElement === window.checkOpener && "
                    "!document.querySelector('#dialogbody').childElementCount"
                )
        ui.wait("!window.checkOpener.isConnected")
        if dismiss == "early":
            ui.wait(f"document.activeElement === {CHECK_BUTTON}")
        elif dismiss:
            ui.wait("document.querySelector('#dialog[open] #dialogbody [role=status]')")
            ui.click("#close" if dismiss == "close" else "#dialogactions button")
            ui.wait(f"document.activeElement === {CHECK_BUTTON}")
            if dismiss == "activity":
                ui.click("#activity-toggle")
                ui.wait("document.querySelector('#dialog[open] #activity-summary')")
            elif dismiss == "retry":
                ui.by_text("Check render speed")
                choose(ui, "#dialog[open] [name=checkSize]", "512")

    ui.wait("window.scanDone")
    assert scan.call_count == before + (2 if dismiss == "retry" else 1)
    if dismiss == "activity":
        assert ui.js("!!document.querySelector('#dialog[open] #activity-summary')")
        ui.click("#close")
    elif dismiss == "retry":
        assert ui.js("document.querySelector('#dialog[open] [name=checkSize]')?.value === '512'")
        assert ui.js("document.querySelector('#dialog-status').hidden")
        ui.click("#close")
    elif dismiss:
        assert not ui.js("document.querySelector('#dialog').open")
        assert ui.js(f"document.activeElement === {CHECK_BUTTON}")
    else:
        assert ui.js("!!document.querySelector('#dialog[open] [name=checkSize]')"), (
            "The Hardware refresh discarded the render check"
        )
        assert ui.js("document.activeElement.name === 'checkModel'")


def import_during_scan(ui):
    """A finished checkpoint import switches the library to Installed."""
    started, release = threading.Event(), threading.Event()

    def copy(*_):
        started.set()
        assert release.wait(15)
        return {"ok": True}

    with (
        hold_reply(ui, "image-components") as scanned,
        patch.object(
            QFileDialog, "getOpenFileName", return_value=(str(ui.root / "example.safetensors"), "")
        ),
        patch.object(ui.app.hub, "import_checkpoint", side_effect=copy),
    ):
        try:
            ui.by_text("Import checkpoint")
            ui.by_text("Choose file to copy")
            ui.wait_event(started)
            ui.by_text("Check render speed")
            ui.wait_event(scanned)
        finally:
            release.set()
        ui.wait(
            "document.querySelector('#library .tabs .chosen').textContent.includes('Installed')"
        )
    ui.wait(
        "document.querySelector('#dialog[open] #dialogbody')?.innerText.includes('The model library changed.')"
    )
    assert not ui.js("!!document.querySelector('#dialog [name=checkModel]')")
    ui.click("#close")
    ui.wait("!document.querySelector('#dialog').open")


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
        scan.assert_not_called()
        hardware_scan(ui, scan)
        choose(ui, "[name=checkSize]", "384")
        render.assert_not_called()
        ui.by_text("Run local check")
        ui.wait("document.getElementById('dialogbody').innerText.includes('Render completed')")
        render.assert_called_once()
        assert render.call_args.args[3]["device"] == "cpu"
        assert render.call_args.args[3]["width"] == 384
        ui.click("#close")
        ui.wait(f"document.activeElement === {CHECK_BUTTON}")
        hardware_scan(ui, scan, "early")
        hardware_scan(ui, scan, "close")
        hardware_scan(ui, scan, "activity")
        hardware_scan(ui, scan, "retry")
        import_during_scan(ui)
        render.assert_called_once()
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
