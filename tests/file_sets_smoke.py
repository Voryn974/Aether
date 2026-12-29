"""Run File sets through the desktop, using tiny local fixtures for every Hub response."""

import json
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

from aether import models
from aether.genio import Call
from tests.desktop_case import desktop_case
from tests.instructions_smoke import choose
from tests.test_checkpoint_import import checkpoint
from tests.test_image_controls import VAE, weights
from tests.test_models import REV, SAFE, Response, sibling, snapshot

SD = "stable-diffusion-v1-5/stable-diffusion-v1-5"
LCM = "latent-consistency/lcm-lora-sdv1-5"
MSE = "stabilityai/sd-vae-ft-mse-original"
AUDIO = "Comfy-Org/stable-audio-open-1.0"
T5 = "google-t5/t5-base"
XL = "stabilityai/stable-diffusion-xl-base-1.0"
ADAPTER = weights(
    [
        ("unet.attn2.to_k.lora_up.weight", [4, 2]),
        ("unet.attn2.to_k.lora_down.weight", [2, 768]),
    ]
)
FILES = {
    SD: ("v1-5-pruned-emaonly.safetensors", checkpoint()),
    LCM: ("pytorch_lora_weights.safetensors", ADAPTER),
    MSE: ("vae-ft-mse-840000-ema-pruned.safetensors", VAE),
    AUDIO: ("stable-audio-open-1.0.safetensors", SAFE),
    T5: ("model.safetensors", SAFE),
    # A valid offer under the expected owner, but the wrong file for the starter.
    XL: ("alternative.safetensors", SAFE),
}


class FixtureHub:
    def __init__(self):
        self.lookups = []
        self.downloads = []
        self.waiting = threading.Event()
        self.stopped = threading.Event()

    def open(self, url, cancelled):
        for repo, (name, data) in FILES.items():
            if url == f"https://huggingface.co/api/models/{repo}?blobs=true":
                self.lookups.append(repo)
                metadata = snapshot(sibling(name, data), id=repo, pipeline_tag="text-to-image")
                return Response(json.dumps(metadata).encode())
            if url == f"https://huggingface.co/{repo}/resolve/{REV}/{name}":
                self.downloads.append(repo)
                if repo == LCM and not self.stopped.is_set():
                    # Hold the second transfer until Stop reaches the real library job.
                    self.waiting.set()
                    deadline = time.monotonic() + 12
                    while not cancelled() and time.monotonic() < deadline:
                        time.sleep(0.01)
                    assert cancelled(), "Stop failed to reach the active transfer"
                    self.stopped.set()
                return Response(data)
        raise AssertionError("Unexpected request in offline File sets test")


def idle(ui):
    ui.wait(
        "!document.querySelector('#library .meter') && !document.querySelector('[name=fileSet]').disabled",
        12,
    )


def text_rows(ui, selector):
    nodes = f"document.querySelectorAll({json.dumps(selector)})"
    return json.loads(ui.js(f"JSON.stringify(Array.from({nodes}, x=>x.textContent))"))


def review(ui, service, expected):
    before = len(service.lookups)
    transfers = list(service.downloads)
    ui.by_text("Review downloads")
    ui.wait("document.querySelector('#dialog[open]')")
    repos = text_rows(ui, "#dialogbody code")
    assert repos == expected, repos
    assert len(service.lookups) == before
    ui.click("#dialogactions .primary")
    ui.wait("document.querySelector('#dialog[open] .setup-review')", 12)
    assert service.lookups[before:] == expected
    assert service.downloads == transfers
    rows = text_rows(ui, ".setup-review")
    assert len(rows) == len(expected)
    for repo, row in zip(expected, rows, strict=True):
        name, data = FILES[repo]
        assert name in row and repo in row and sibling(name, data)["lfs"]["sha256"] in row
        assert "License" in row and "Destination" in row and str(ui.app.hub.root) in row


def image_set(ui, service):
    ui.click("#models")
    ui.by_text("File sets")
    ui.wait("document.querySelector('[name=fileSet]')?.value === 'sd15'")
    assert ui.js("document.querySelectorAll('.setup-choice input').length") == 2
    assert ui.js("document.querySelectorAll('.setup-choice input:checked').length") == 0
    ui.check_size()
    ui.by_text("Review downloads")
    ui.by_text("Cancel")
    idle(ui)
    assert not ui.app.downloads and not service.lookups
    review(ui, service, [SD])
    ui.by_text("Cancel")
    idle(ui)
    assert not service.downloads and not ui.app.hub.inventory()
    for index in (2, 3):
        ui.click(f".setup-file:nth-child({index}) .setup-choice input")
    assert ui.js("document.querySelectorAll('.setup-choice input:checked').length") == 2
    ui.capture("sd15")
    review(ui, service, [SD, LCM, MSE])
    ui.capture("review")
    ui.click("#dialogactions .primary")
    ui.wait_event(service.waiting, 10)
    ui.wait("document.querySelector('#library .meter').textContent.includes('File 2 of 3')")
    assert ui.js("document.querySelector('[name=fileSet]').disabled")
    ui.click("#library .meter button")
    ui.wait_event(service.stopped)
    idle(ui)
    assert [x["repo"] for x in ui.app.hub.inventory()] == [SD]
    assert service.downloads == [SD, LCM]
    assert not list(ui.app.hub.root.rglob("*.part"))
    assert "1 / 1 required installed" in ui.js("document.querySelector('.model-setup').textContent")
    # Retry must review and fetch only missing optional files.
    review(ui, service, [LCM, MSE])
    ui.click("#dialogactions .primary")
    idle(ui)
    assert service.downloads == [SD, LCM, LCM, MSE]
    assert "Files ready" in ui.js("document.querySelector('.model-setup').textContent")
    files = {item["repo"]: item for item in ui.app.hub.inventory()}
    assert set(files) == {SD, LCM, MSE}
    names = text_rows(ui, ".setup-file code")
    assert names == [
        files[repo]["category"] + "/" + files[repo]["local_name"] for repo in (SD, LCM, MSE)
    ]
    ui.capture("ready")
    ui.by_text("Use in studio")
    ui.wait("document.querySelector('.studioform select')?.value==='diffusion'")
    assert ui.js("document.querySelectorAll('.studio-source select')[1].value") == files[SD]["id"]
    assert ui.js("document.querySelector('[name=lora]').value") == files[LCM]["id"]
    assert ui.js("document.querySelector('[name=vae]').value") == files[MSE]["id"]
    assert ui.js("!!document.querySelector('.studio-family.good')")
    ui.check_size()
    ui.by_text("Download VAE")
    ui.wait("document.querySelector('[name=fileSet]')?.value === 'sd15'")
    # Reuse the same installation without extras. The previous Studio selection
    # must not silently put either component back into the next request.
    before = list(service.lookups), list(service.downloads)
    assert not ui.js("!!document.querySelector('.setup-choice input:checked')")
    ui.by_text("Use in studio")
    ui.wait("document.querySelector('.studioform [name=vae]')?.value === ''")
    assert not ui.js("!!document.querySelector('.studioform [name=lora]')")
    assert ui.js("document.querySelectorAll('.studio-source select')[1].value") == files[SD]["id"]
    assert before == (service.lookups, service.downloads)


def missing_file(ui, service):
    ui.click("#models")
    ui.by_text("File sets")
    choose(ui, "[name=fileSet]", "sdxl")
    assert not ui.js("!!document.querySelector('.setup-choice input:checked')")
    before = list(service.downloads)
    ui.by_text("Review downloads")
    ui.by_text("Check files")
    ui.wait(
        "document.querySelector('#toast').textContent.includes('unavailable from the expected publisher')"
    )
    idle(ui)
    assert service.lookups[-1] == XL
    assert service.downloads == before
    assert not ui.js("document.querySelector('#dialog').open")


def sound_set(ui, service):
    choose(ui, "[name=fileSet]", "audio")
    assert "0 / 2 required installed" in ui.js("document.querySelector('.model-setup').textContent")
    ui.click("#tips-toggle")
    ui.wait(
        "document.querySelector('#tips-body').textContent.includes('text_encoders/model.safetensors')"
    )
    ui.click("#tips-toggle")
    review(ui, service, [AUDIO, T5])
    ui.click("#dialogactions .primary")
    idle(ui)
    assert service.downloads[-2:] == [AUDIO, T5]
    panel = ui.js("document.querySelector('.model-setup').textContent")
    assert "2 / 2 required installed" in panel and "Files ready" in panel
    files = {item["repo"]: item for item in ui.app.hub.inventory()}
    assert files[AUDIO]["category"] == "checkpoints"
    assert files[T5]["category"] == "text_encoders"
    encoder = files[T5]["local_name"]
    assert encoder == "t5-base-" + files[T5]["id"][:16] + ".safetensors"
    ui.click("#tips-toggle")
    ui.wait(
        "document.querySelector('#tips-body').textContent.includes('text_encoders/" + encoder + "')"
    )
    ui.click("#tips-toggle")
    ui.by_text("Use in studio")
    ui.wait("document.querySelector('.studioform select')?.value==='comfy'")
    ui.by_text("Workflow JSON")
    ui.wait("document.querySelector('#dialog[open] textarea')")
    graph = json.loads(ui.js("document.querySelector('#dialog textarea').value"))
    inputs = [node["inputs"] for node in graph.values()]
    assert any(node.get("ckpt_name") == files[AUDIO]["local_name"] for node in inputs)
    assert any(node.get("clip_name") == files[T5]["local_name"] for node in inputs)
    ui.click("#close")
    ui.check_size()


def run():
    capture = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    hardware = models.ModelHub.hardware
    service = FixtureHub()
    with (
        patch.object(
            models.ModelHub,
            "hardware",
            lambda self: {**hardware(self), "sd_cli": True, "disk": 64 << 30},
        ),
        patch.object(models, "_tool", return_value=None),
        patch.object(models, "_open", side_effect=service.open),
        patch.object(
            Call, "send", side_effect=AssertionError("Unexpected provider request")
        ) as network,
        desktop_case(capture_dir=capture) as ui,
    ):
        image_set(ui, service)
        missing_file(ui, service)
        sound_set(ui, service)
        network.assert_not_called()


if __name__ == "__main__":
    run()
