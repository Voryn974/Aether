"""Keep a Studio prompt through blocked components and an interrupted download."""

import hashlib
import json
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from aether import diffusion, models
from tests.desktop_case import desktop_case
from tests.desktop_smoke import PNG
from tests.download_resume_smoke import BLOCK, BODY, REPO, Stub, request_file, review_resume
from tests.instructions_smoke import choose
from tests.test_checkpoint_import import checkpoint
from tests.test_image_controls import VAE, XL_LORA, weights

PROMPT = "A lighthouse above a calm sea, morning mist"
NEGATIVE = "crowds, text"
SD_LORA = weights(
    [("unet.attn2.to_k.lora_up.weight", [4, 2]), ("unet.attn2.to_k.lora_down.weight", [2, 768])]
)


def install(hub, repo, name, data, kind="image"):
    digest = hashlib.sha256(data).hexdigest()
    item = models._Artifact(repo, "c" * 40, name, len(data), digest, kind, "mit")
    hub._path(item).write_bytes(data)
    hub._manifest(item.id).write_text(json.dumps(asdict(item)))
    return item.id


def assert_draft(ui):
    assert ui.js("document.querySelector('.studioform textarea').value") == PROMPT
    assert ui.js("document.querySelector('.params input[type=text]').value") == NEGATIVE


def blocked(ui, text):
    assert ui.js("document.querySelector('[name=generate]').disabled")
    assert text in ui.js("document.querySelector('.studioform').textContent")
    assert_draft(ui)


def run():
    capture = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    service = Stub()
    service.ignore_next_range = False
    renders = []

    def render(_args, work, _progress, _cancelled):
        renders.append((work / "positive.txt").read_text())
        (work / "result.png").write_bytes(PNG)

    program = Path(sys.executable).resolve()
    with tempfile.TemporaryDirectory() as folder:
        library = Path(folder) / "models"
        hub = models.ModelHub(library)
        base = install(hub, "Example/base", "base.safetensors", checkpoint())
        xl_lora = install(hub, "Example/xl", "xl.safetensors", XL_LORA, "lora")
        sd_lora = install(hub, "Example/sd", "sd.safetensors", SD_LORA, "lora")
        xl_vae = install(hub, "madebyollin/sdxl-vae-fp16-fix", "sdxl.vae.safetensors", VAE)
        sd_vae = install(hub, "stabilityai/sd-vae-ft-mse-original", "vae.safetensors", VAE)
        with (
            patch.object(models, "_open", side_effect=service.open),
            patch.object(
                models, "_tool", side_effect=lambda n, **_: program if n == "sd-cli" else None
            ),
            patch("aether.render_devices._scan", return_value={}),
            patch.object(diffusion, "_render", side_effect=render),
            patch.object(diffusion, "_png", return_value=PNG),
            desktop_case(capture_dir=capture, test_library=library) as ui,
        ):
            hub = ui.app.hub
            ui.click("#sidebar [data-screen=studio]")
            ui.wait("document.querySelector('[name=device]')?.value==='cpu'")
            assert ui.js("document.querySelectorAll('.studio-source select')[1].value") == base
            ui.write(".studioform textarea", PROMPT)
            ui.click(".studio-switch button:nth-child(2)")
            ui.click(".params summary")
            ui.write(".params input[type=text]", NEGATIVE)
            ui.click(".adapters summary")
            ui.by_text("Add LoRA")
            choose(ui, "[name=lora]", xl_lora)
            blocked(ui, "LoRA 1 · Incompatible · SDXL with SD 1.x")
            choose(ui, "[name=lora]", sd_lora)
            assert not ui.js("document.querySelector('[name=generate]').disabled")
            choose(ui, "[name=vae]", xl_vae)
            blocked(ui, "VAE · Incompatible · SDXL with SD 1.x")
            ui.check_size()
            ui.js("document.querySelector('[name=vae]').scrollIntoView({block:'center'})")
            ui.capture("blocked-vae")

            # Stop a download midway, then return to the same draft.
            ui.click("#models")
            request_file(ui, REPO)
            ui.wait_event(service.waiting)
            ui.click("#library .meter button")
            ui.by_text("Review in Installed")
            ui.wait("document.querySelector('#library .setup-review progress')")
            assert hub.partials()[0]["received"] == BLOCK
            ui.click("#sidebar [data-screen=studio]")
            ui.wait("document.querySelector('.studioform [name=vae]')")
            blocked(ui, "VAE · Incompatible · SDXL with SD 1.x")
            ui.click("#models")
            ui.by_text("Review in Installed")
            review_resume(ui)
            ui.click("#dialogactions .primary")
            ui.wait("document.querySelector('#library').textContent.includes('Start & test')")
            assert service.transfers == [(REPO, 0), (REPO, BLOCK)]
            assert not hub.partials()
            assert any(Path(row["path"]).read_bytes() == BODY for row in hub.inventory())

            ui.click("#sidebar [data-screen=studio]")
            ui.wait("document.querySelector('.studioform [name=vae]')")
            assert_draft(ui)
            choose(ui, "[name=vae]", sd_vae)
            ui.by_text("Generate image")
            ui.wait("document.querySelector('.studio-review')")
            text = ui.js("document.querySelector('.studio-review').textContent")
            assert "VAE · Compatible · SD 1.x" in text and PROMPT in text
            assert not renders
            ui.by_text("Render locally")
            ui.wait("document.querySelector('.display img')?.naturalWidth===1", 15)
            assert len(renders) == 1 and renders[0].startswith(PROMPT)
            assert_draft(ui)


if __name__ == "__main__":
    run()
