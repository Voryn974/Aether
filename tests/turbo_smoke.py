"""Exercise Turbo presets, consent and simulated results through the real Qt desktop."""

from contextlib import nullcontext
from unittest.mock import patch

from aether import diffusion, generation, models
from aether.genio import Call
from tests.desktop_case import desktop_case
from tests.instructions_smoke import choose
from tests.studio_smoke import CHECKPOINT, CPU, PNG_OUTPUT

SD = {
    **CHECKPOINT,
    "repo": "stabilityai/sd-turbo",
    "file": "sd_turbo.safetensors",
    "local_name": "sd_turbo-1234567890abcdef.safetensors",
    "family": "sd2",
    "turboVariant": "sd",
}
XL = "sd_xl_turbo_1.0_fp16.safetensors"
Z_FILES = ["z_image_turbo_bf16.safetensors", "qwen_3_4b.safetensors", "ae.safetensors"]
PROMPT = "Teapot in the morning light"


def entry(name, family, **extra):
    return {"id": name, "label": name, "family": family, **extra}


def check_preset(ui, title, sampler):
    ui.wait(f"document.querySelector('.studio-turbo')?.innerText.includes('{title}')")
    assert ui.js("document.querySelectorAll('.studio-turbo .studio-quality button').length") == 4
    for key, value in (
        ("width", "512"),
        ("height", "512"),
        ("steps", "2"),
        ("cfg", "1"),
        ("sampler", sampler),
        ("scheduler", "simple"),
    ):
        assert ui.js(f"document.querySelector('[name={key}]').value") == value, key


def check_settings(options, steps, sampler, side=512):
    assert options["width"] == options["height"] == side
    assert options["steps"] == steps and options["cfg"] == 1
    assert options["sampler"] == sampler and options["scheduler"] == "simple"
    assert options["negative"] == ""


def main():
    native = {
        "devices": [CPU],
        "checkpoints": [entry(SD["id"], "sd2", turboVariant="sd")],
        "loras": [],
        "vae": [],
    }
    remote = {
        "checkpoints": [
            entry(XL, "sdxl", turboVariant="sdxl"),
            entry(Z_FILES[0], "zimage", zImage=True, files=Z_FILES),
            entry("unknown-turbo.safetensors", "sdxl"),
            entry("incomplete.safetensors", "zimage", zImage=True, files=Z_FILES[:2]),
        ],
        "loras": [],
        "vae": [],
    }
    hardware = models.ModelHub.hardware
    with (
        patch.object(
            Call, "send", side_effect=AssertionError("Unexpected service request")
        ) as network,
        patch.object(models, "_open", side_effect=AssertionError("Unexpected Hub request")) as hub,
        patch.object(models.ModelHub, "hardware", lambda self: {**hardware(self), "sd_cli": True}),
        patch.object(models.ModelHub, "inventory", return_value=[SD]),
        patch.object(models.ModelHub, "image_components", return_value=native),
        patch.object(models.ModelHub, "image_model", return_value=nullcontext((None, None))),
        patch.object(diffusion, "generate", return_value=PNG_OUTPUT) as render,
        patch.object(generation, "comfy_components", return_value=remote) as scan,
        patch.object(generation, "generate", return_value=PNG_OUTPUT) as send,
        desktop_case() as ui,
    ):
        if ui.js("!!document.getElementById('rail')"):
            ui.click("#rail [data-screen=chat]")
        ui.by_text("Create studio")
        check_preset(ui, "SD Turbo", "euler")
        ui.write(".studioform textarea", PROMPT)
        ui.by_text("4 steps")
        ui.by_text("Generate image")
        ui.wait("document.querySelector('.studio-review')?.innerText.includes('4 steps · CFG 1')")
        render.assert_not_called()
        ui.by_text("Render locally")
        ui.wait("document.querySelector('.display img')?.naturalWidth===1")
        assert render.call_count == 1 and render.call_args.args[2] == PROMPT
        check_settings(render.call_args.args[3], 4, "euler")

        choose(ui, ".studioform select", "comfy")
        choose(ui, "[name=comfyService]", "desktop")
        scan.assert_not_called()
        ui.by_text("Connect ComfyUI")
        ui.wait(f"document.querySelector('.scan select')?.value === '{XL}'")
        assert scan.call_args.kwargs["comfy_desktop"] is True
        check_preset(ui, "SDXL Turbo", "euler_ancestral")
        ui.click(".studio-switch button:nth-child(2)")
        ui.click(".params summary")
        ui.write(".params .studio-prompt input", "mist")
        choose(ui, "[name=scheduler]", "karras")
        ui.by_text("Reset Turbo")
        ui.by_text("Cancel")
        assert ui.js("document.querySelector('.params .studio-prompt input').value") == "mist"
        ui.by_text("Reset Turbo")
        ui.click("#dialogactions .primary")
        check_preset(ui, "SDXL Turbo", "euler_ancestral")
        ui.by_text("3 steps")
        ui.by_text("Generate image")
        ui.wait("document.querySelector('.studio-review')?.innerText.includes('127.0.0.1:8000')")
        send.assert_not_called()
        ui.by_text("Send to ComfyUI")
        ui.wait("document.querySelectorAll('.studio-take').length === 2")
        request = send.call_args.args[0]
        assert request["model"] == XL and request["comfyDesktop"] and request["prompt"] == PROMPT
        check_settings(request["options"], 3, "euler_ancestral")

        choose(ui, ".scan select", Z_FILES[0])
        ui.wait("document.querySelector('.studio-turbo')?.innerText.includes('Z-Image Turbo')")
        assert ui.js("document.querySelector('.params').textContent.includes('9 steps · CFG 1')")
        assert not ui.js("document.querySelector('[name=cfg], [name=sampler], [name=clipSkip]')")
        ui.check_size()
        ui.by_text("Generate image")
        ui.wait("document.querySelector('.studio-review')?.innerText.includes('Z-Image Turbo')")
        review = ui.js("document.querySelector('.studio-review').innerText")
        assert all(name in review for name in Z_FILES) and "9 steps · CFG 1" in review
        assert send.call_count == 1
        ui.by_text("Send to ComfyUI")
        ui.wait("document.querySelectorAll('.studio-take').length === 3")
        request = send.call_args.args[0]
        assert request["model"] == Z_FILES[0] and request["comfyDesktop"]
        assert request["options"]["zImage"] is True
        check_settings(request["options"], 9, "res_multistep", 1024)

        choose(ui, ".scan select", "incomplete.safetensors")
        assert ui.js("document.querySelector('[name=generate]').disabled")
        choose(ui, ".scan select", "unknown-turbo.safetensors")
        assert not ui.js("document.querySelector('.studio-turbo')")
        choose(ui, ".scan select", XL)
        assert ui.js("document.querySelector('[name=steps]').value") == "3"
        assert send.call_count == 2 and scan.call_count == 1
        network.assert_not_called()
        hub.assert_not_called()
    print("SD Turbo, SDXL Turbo and Z-Image Turbo desktop presets and approvals passed.")


if __name__ == "__main__":
    main()
