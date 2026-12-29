"""The selected ComfyUI installation controls every route without auto-probing."""

from unittest.mock import patch

from aether import generation
from aether.genio import Call
from tests.desktop_case import desktop_case
from tests.instructions_smoke import choose
from tests.studio_smoke import PNG_OUTPUT
from tests.test_training import Trainer


def main():
    trainer = Trainer()
    backend = {
        "checkpoints": [
            {"id": "landscapes.safetensors", "label": "landscapes.safetensors", "family": "sd15"}
        ],
        "loras": [],
        "vae": [],
    }
    with (
        patch.object(generation, "comfy_components", return_value=backend) as scan,
        patch.object(generation, "generate", return_value=PNG_OUTPUT) as sent,
        patch.object(
            Call, "send", autospec=True, side_effect=lambda _call, *a, **k: trainer.send(*a, **k)
        ) as requests,
        desktop_case() as ui,
    ):
        if ui.js("!!document.getElementById('rail')"):
            ui.click("#rail [data-screen=chat]")
        ui.by_text("Create studio")
        choose(ui, ".studioform select", "comfy")
        choose(ui, "[name=comfyService]", "desktop")
        assert not scan.called
        ui.by_text("Connect ComfyUI")
        ui.wait("document.querySelector('.scan select')?.value==='landscapes.safetensors'")
        assert scan.call_args.kwargs["comfy_desktop"] is True
        ui.write(".studioform textarea", "Fog above a meadow")
        ui.by_text("Generate image")
        ui.wait("document.querySelector('.studio-review')?.innerText.includes('127.0.0.1:8000')")
        assert not sent.called
        ui.by_text("Send to ComfyUI")
        ui.wait("document.querySelector('.display img')")
        assert sent.call_args.args[0]["comfyDesktop"] is True
        ui.click(".studioform .adapters > summary")
        ui.by_text("Train LoRA")
        ui.wait("document.querySelector('.studio-train')?.innerText.includes('127.0.0.1:8000')")
        ui.by_text("Scan local trainer")
        ui.wait("document.querySelector('.studio-train [name=caption]')")
        assert requests.called and all(r.args[0].comfy_desktop for r in requests.call_args_list)
        ui.click("#close")
        choose(ui, "[name=comfyService]", "standard")
        assert scan.call_count == 1
        assert ui.js("!document.querySelector('.scan select').value")
        assert ui.js(
            "document.querySelector('.studioform textarea').value === 'Fog above a meadow'"
        )
        ui.by_text("Connect ComfyUI")
        ui.wait("document.querySelector('.scan select')?.value==='landscapes.safetensors'")
        assert scan.call_args.kwargs["comfy_desktop"] is False
        ui.by_text("Reuse settings")
        ui.wait("document.querySelector('#toast').innerText.includes('original ComfyUI service')")
        ui.by_text("Train LoRA")
        ui.wait("document.querySelector('.studio-train')?.innerText.includes('127.0.0.1:8188')")
        assert not ui.js("document.querySelector('.studio-train [name=caption]')")
        ui.click("#close")
        ui.by_text("Sound")
        choose(ui, ".studioform select", "comfy")
        choose(ui, "[name=comfyService]", "desktop")
        ui.write(".studioform textarea", "Leaves in the wind")
        ui.by_text("Generate sound")
        ui.wait("document.querySelector('#dialog[open]')?.innerText.includes('127.0.0.1:8000')")
        ui.by_text("Cancel")
        assert sent.call_count == 1
    print("Desktop port selection, consent, media, training and switch cleanup passed.")


if __name__ == "__main__":
    main()
