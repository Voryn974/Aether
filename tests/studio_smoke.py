"""Review batches in the real desktop with simulated renderer, GPU and API responses."""

import json
import sys
import threading
import time
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog

from aether import diffusion, generation, models, render_devices
from aether.genio import GenerationError
from tests.desktop_case import desktop_case
from tests.desktop_smoke import PNG
from tests.instructions_smoke import choose

CHECKPOINT = {
    "id": "d" * 64,
    "kind": "image",
    "category": "checkpoints",
    "file": "landscapes.safetensors",
    "fit": {"reason": "Sample checkpoint."},
    "repo": "example/landscapes",
    "local_name": "landscapes.safetensors",
}
CPU = {"id": "cpu", "label": "CPU", "gpu": False}
GPU = {"id": "vulkan0", "label": "GPU · Test renderer (Vulkan0)", "gpu": True}
PNG_OUTPUT = {"mime": "image/png", "data": PNG}


def weights(path: Path, category: str):
    """Create inert component weights for the native import picker."""
    if category == "loras":
        names = {"layer.lora_down.weight": [1, 2], "layer.lora_up.weight": [2, 1]}
    else:
        names = {"decoder.conv_in.weight": [1, 4, 1, 1], "decoder.conv_out.weight": [3, 1, 1, 1]}
    pointers, start = {}, 0
    for name, shape in names.items():
        end = start + 2 * shape[0] * shape[1]
        pointers[name] = {"dtype": "F16", "shape": shape, "data_offsets": [start, end]}
        start = end
    header = json.dumps(pointers).encode("ascii")
    path.write_bytes(len(header).to_bytes(8, "little") + header + bytes(start))


def wildcards(ui):
    ui.write(".studioform textarea", "A ridge in")
    ui.click('[aria-label="Wildcards for prompt"]')
    ui.wait("document.querySelector('.studio-list-editor')")
    ui.write(".studio-list-editor", "[light]\nmoonlight\nmorning mist\n\n[light]\ninvalid")
    assert ui.js("document.querySelector('#dialogactions .primary').disabled")
    ui.write(".studio-list-editor", "[light]\nmoonlight\nmorning mist")
    ui.js("""{
        const picker=document.querySelector('#dialog input[type=file]');
        const selection=new DataTransfer();
        selection.items.add(new File(['ink\\ngouache\\n'],'medium.txt',{type:'text/plain'}));
        picker.files=selection.files;
        picker.dispatchEvent(new Event('change'));
    }""")
    ui.wait("document.querySelector('.studio-list-editor').value.includes('[medium]')")
    ui.capture("wildcards")
    written = ui.root / "wildcards.txt"
    with patch.object(QFileDialog, "getSaveFileName", return_value=(str(written), "")):
        ui.by_text("Export .txt")
        for _ in range(80):
            if written.exists():
                break
            QTest.qWait(40)
        assert (
            written.read_text("utf-8")
            == "[light]\nmoonlight\nmorning mist\n\n[medium]\nink\ngouache"
        )
    ui.by_text("__light__")
    ui.wait("document.querySelector('.studioform textarea').value==='A ridge in __light__'")


def load_component(ui, key, name):
    source = ui.root.resolve() / (name + ".safetensors")
    weights(source, key)
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(source), "")):
        ui.by_text("Import LoRA" if key == "loras" else "Import VAE")
        ui.wait(
            "document.querySelector('#toast').textContent.includes(" + json.dumps(source.name) + ")"
        )
    assert source.read_bytes() == (ui.app.hub.root / key / source.name).read_bytes()


def test_controls(ui):
    assert ui.js(
        "document.querySelector('.studio-switch button').getAttribute('aria-pressed')==='true'"
    )
    ui.by_text("Fast")
    assert ui.js("document.querySelector('[name=steps]').value==='12'")
    ui.by_text("Balanced")
    ui.click(".studio-switch button:nth-child(2)")
    choose(ui, "[name=device]", "vulkan0")
    ui.click(".params summary")
    ui.write(".params input[type=text]", "avoid __light__")
    ui.write("[name=seed]", "42")
    choose(ui, "[name=iterations]", "3")
    choose(ui, "[name=sampler]", "heun")
    choose(ui, "[name=scheduler]", "karras")
    choose(ui, "[name=clipSkip]", "2")
    choose(ui, "[name=tile]", "xy")
    ui.click(".adapters summary")
    ui.wait("document.querySelector('.adapters').open")
    load_component(ui, "loras", "Drawing")
    load_component(ui, "vae", "Colors")
    ui.write("[name=weight]", "-0.35")
    ui.click("[name=vaeTiling]")
    ui.js("document.querySelector('.adapters').scrollIntoView()")
    ui.capture("components")
    ui.click(".advancedDevice summary")
    ui.wait("document.querySelector('[name=loraApply]').offsetWidth>0")
    choose(ui, "[name=encoder]", "cpu")
    choose(ui, "[name=attention]", "flash")
    choose(ui, "[name=segmented]", "on")
    choose(ui, "[name=batchedCfg]", "off")
    choose(ui, "[name=loraApply]", "forward")
    choose(ui, "[name=tileSize]", "320")
    ui.write("[name=tileOverlap]", "0.15")
    ui.write("[name=threads]", "2")
    ui.write("[name=ram]", "7.25")
    ui.write("[name=vram]", "5.5")
    ui.click("[name=offload]")
    ui.js("document.querySelector('.advancedDevice').scrollIntoView()")
    ui.capture("devices")
    ui.window.resize(736, 580)
    ui.wait("window.innerWidth < 740")
    ui.check_size()
    ui.capture("narrow")
    ui.window.resize(1380, 900)
    ui.wait("window.innerWidth === 1380")


def test_render(ui, renders):
    ui.by_text("Generate image")
    ui.wait("document.querySelector('.studio-review')")
    text = ui.js("document.querySelector('.studio-review').textContent")
    assert not renders
    assert "GPU · Test renderer" in text and "CLIP encoder · CPU" in text
    assert "Drawing.safetensors × -0.35" in text and "Colors.safetensors" in text
    assert "VAE tiles · 320 px · 15% overlap" in text and "5.5 GiB" in text
    assert "Seed 42" in text and "Seed 44" in text and "__light__" not in text
    ui.by_text("Cancel")
    assert not renders
    ui.by_text("Generate image")
    ui.wait("document.querySelector('.studio-review')")
    ui.capture("review")
    ui.by_text("Render locally")
    ui.wait(
        "document.querySelectorAll('.studio-take').length===3 && !document.querySelector('.meter')",
        15,
    )
    assert len(renders) == 3
    for index, (prompt, options) in enumerate(renders):
        assert prompt == "A ridge in " + options["negative"].removeprefix("avoid ")
        assert options["seed"] == index + 42 and options["device"] == "vulkan0"
        assert options["loras"][0]["weight"] == -0.35 and len(options["vae"]) == 64
        assert options["sampler"] == "heun" and options["scheduler"] == "karras"
        assert options["tile"] == "xy" and options["vaeTiling"] and options["clipSkip"] == 2
        assert options["compute"] == {
            "threads": 2,
            "ram": 7.25,
            "vram": 5.5,
            "encoder": "cpu",
            "offload": True,
            "attention": "flash",
            "segmented": "on",
            "batchedCfg": "off",
            "loraApply": "forward",
            "tileSize": 320,
            "tileOverlap": 0.15,
        }
    ui.js("document.querySelector('#studio').scrollTop=0")
    ui.capture("gallery")
    ui.by_text("Take 2")
    ui.by_text("Reuse settings")
    ui.wait("document.querySelector('[name=seed]').value==='43'")
    for name, value in (
        ("iterations", "1"),
        ("device", "vulkan0"),
        ("tileSize", "320"),
        ("threads", "2"),
        ("weight", "-0.35"),
    ):
        assert ui.js(f"document.querySelector('[name={name}]').value") == value
    assert ui.js("document.querySelector('.studio-lora input[type=range]').value") == "-0.35"
    ui.by_text("Reset device settings")
    assert ui.js("document.querySelector('[name=threads]').value==='0'")
    ui.by_text("New seed")
    assert ui.js("document.querySelector('[name=seed]').value==='-1'")


def test_cancellation(ui, renders, waiting):
    choose(ui, "[name=iterations]", "3")
    ui.by_text("Generate image")
    ui.by_text("Render locally")
    ui.wait_event(waiting, 12)
    ui.wait("document.querySelector('.meter')?.textContent.includes('Iteration 2 of 3')")
    ui.click(".meter button")
    ui.wait("!document.querySelector('.meter')", 10)
    assert len(renders) == 5
    assert ui.js("document.querySelectorAll('.studio-take').length===4")


def test_other_engines(ui, scanned, sent):
    assert not scanned.called
    choose(ui, ".studioform select", "comfy")
    assert not scanned.called
    ui.by_text("Connect ComfyUI")
    ui.wait("document.querySelector('.scan select').value==='landscapes.safetensors'")
    assert scanned.call_count == 1
    assert not ui.js("document.querySelector('.advancedDevice')")
    choose(ui, ".scan select", "dev.safetensors")
    assert ui.js("document.querySelector('[name=fluxGuidance]').value ==='3.5'")
    assert ui.js("document.querySelector('[name=steps]').value ==='20'")
    assert not ui.js(
        "document.querySelector('[name=vae], [name=sampler], [name=clipSkip], [name=cfg]')"
    )
    ui.write("[name=fluxGuidance]", "4.2")
    choose(ui, ".scan select", "schnell.safetensors")
    assert ui.js("document.querySelector('[name=steps]').value ==='4'")
    assert not ui.js("document.querySelector('[name=fluxGuidance]')")
    choose(ui, ".scan select", "dev.safetensors")
    assert ui.js("document.querySelector('[name=fluxGuidance]').value ==='4.2'")
    choose(ui, ".scan select", "other.safetensors")
    assert ui.js("document.querySelector('[name=generate]').disabled")
    choose(ui, ".scan select", "landscapes.safetensors")
    assert ui.js("document.querySelector('[name=steps]').value ==='24'")
    choose(ui, "[name=iterations]", "1")
    ui.by_text("Add LoRA")
    assert ui.js("document.querySelector('.studio-family').textContent.includes('Unknown')")
    choose(ui, "[name=lora]", "b" * 64)
    assert ui.js("document.querySelector('.studio-family').textContent.includes('Incompatible')")
    assert ui.js("document.querySelector('.studioform button.primary').disabled")
    choose(ui, "[name=lora]", "e" * 64)
    ui.by_text("Use as input")
    ui.wait("document.querySelector('.studio-start img')?.naturalWidth===1")
    ui.write("[name=strength]", "43")
    ui.by_text("Match aspect ratio")
    ui.capture("source")
    ui.by_text("Generate image")
    assert not sent.called
    ui.wait("document.querySelector('#dialog[open] [name=confirmUnknown]')")
    assert ui.js("document.querySelector('#dialogactions .primary').disabled")
    assert ui.js("document.querySelector('.studio-review').textContent.includes('43% denoise')")
    assert ui.js("document.querySelector('.studio-review').textContent.includes('input folder')")
    ui.capture("unknown")
    ui.click("[name=confirmUnknown]")
    ui.by_text("Cancel")
    assert not sent.called
    ui.by_text("Generate image")
    ui.wait("document.querySelector('#dialog[open] [name=confirmUnknown]')")
    assert not ui.js("document.querySelector('#dialog[open] [name=confirmUnknown]').checked")
    ui.click("[name=confirmUnknown]")
    ui.by_text("Send to ComfyUI")
    ui.wait("!document.querySelector('.meter')", 10)
    assert sent.call_count == 1
    req = sent.call_args.args[0]
    assert req["provider"] == "comfy" and req["options"]["loras"] == [{"id": "e" * 64, "weight": 1}]
    assert req["options"]["confirmUnknown"] is True
    assert len(req["options"]["initImage"]) == 64 and req["options"]["strength"] == 0.43
    assert ui.app.image_inputs.resolve_image(req["options"]["initImage"]).startswith(b"\x89PNG")
    assert "device" not in req["options"] and "compute" not in req["options"]
    ui.by_text("Remove")
    ui.wait("!document.querySelector('.studio-start')")
    try:
        ui.app.image_inputs.resolve_image(req["options"]["initImage"])
    except GenerationError:
        pass
    else:
        raise AssertionError("Removing the source must invalidate the original image handle")
    ui.by_text("Use as input")
    ui.wait("document.querySelector('.studio-start img')?.naturalWidth===1")
    ui.by_text("Workflow JSON")
    ui.wait("document.querySelector('#dialog textarea')")
    ui.js("""{
      const editor=document.querySelector('#dialog textarea');
      const graph=JSON.parse(editor.value);
      graph['5'].inputs.steps=32;
      editor.value=JSON.stringify(graph);
    }""")
    ui.by_text("Apply workflow")
    assert ui.js(
        "!document.querySelector('.adapters') && !document.querySelector('[name=iterations]')"
    )
    ui.by_text("Restore starter")
    assert ui.js("!!document.querySelector('.adapters')")
    ui.click("#privacy")
    ui.click("button.switch")
    ui.click("#dialogactions .primary")
    ui.wait("document.querySelector('.switch.enabled')")
    ui.write(".keyrow input", "inert-provider")
    ui.click(".keyrow button")
    ui.wait("document.querySelector('.keyrow input').placeholder.includes('added')")
    ui.click("#sidebar [data-screen=studio]")
    choose(ui, ".studioform select", "openai")
    ui.wait("!document.querySelector('.adapters')")
    ui.write(".studioform textarea", "Picture made with __medium__")
    ui.by_text("Generate image")
    ui.wait("document.querySelector('#dialog[open] pre')")
    reviewed = ui.js("document.querySelector('#dialog pre').textContent")
    assert reviewed in ("Picture made with ink", "Picture made with gouache")
    assert sent.call_count == 1
    ui.by_text("Send once")
    ui.wait("!document.querySelector('.meter')", 10)
    assert sent.call_count == 2
    req = sent.call_args.args[0]
    assert req["provider"] == "openai" and req["prompt"] == reviewed and req["options"] == {}


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    hw = models.ModelHub.hardware
    components = models.ModelHub.image_components

    def local_components(hub):
        result = components(hub)
        result["checkpoints"] = [
            {"id": CHECKPOINT["id"], "family": "sd15", "label": CHECKPOINT["file"]}
        ]
        for row in result["loras"]:
            row["family"] = "sd15"
        return result

    renders = []
    waiting = threading.Event()
    devices = [CPU, GPU]

    def render(_exe, _checkpoint, prompt, options, report, cancelled, **_):
        renders.append((prompt, options))
        if len(renders) == 5:
            waiting.set()
            end = time.monotonic() + 12
            while not cancelled() and time.monotonic() < end:
                time.sleep(0.02)
        return PNG_OUTPUT

    with (
        patch.object(models.ModelHub, "hardware", lambda self: {**hw(self), "sd_cli": True}),
        patch.object(models.ModelHub, "inventory", return_value=[CHECKPOINT]),
        patch.object(models.ModelHub, "image_components", local_components),
        patch.object(models.ModelHub, "image_model", return_value=nullcontext((None, None))),
        patch.object(render_devices, "devices", return_value=devices),
        patch.object(diffusion, "generate", side_effect=render),
        patch.object(
            generation,
            "comfy_components",
            return_value={
                "checkpoints": [
                    {
                        "id": "landscapes.safetensors",
                        "label": "landscapes.safetensors",
                        "family": "sd15",
                    },
                    {
                        "id": "dev.safetensors",
                        "label": "dev.safetensors",
                        "family": "flux1",
                        "fluxVariant": "dev",
                    },
                    {
                        "id": "schnell.safetensors",
                        "label": "schnell.safetensors",
                        "family": "flux1",
                        "fluxVariant": "schnell",
                    },
                    {"id": "other.safetensors", "label": "other.safetensors", "family": "flux2"},
                ],
                "loras": [
                    {
                        "id": "b" * 64,
                        "label": "Aerial.safetensors",
                        "source": "comfy",
                        "family": "sdxl",
                    },
                    {
                        "id": "e" * 64,
                        "label": "Poster.safetensors",
                        "source": "comfy",
                        "family": "unknown",
                    },
                ],
                "vae": [],
            },
        ) as scanned,
        patch.object(generation, "generate", return_value=PNG_OUTPUT) as sent,
        desktop_case(capture_dir=path) as ui,
    ):
        if ui.js("!!document.getElementById('rail')"):
            ui.click("#rail [data-screen=chat]")
        ui.by_text("Create studio")
        ui.wait("document.querySelector('[name=device]')?.value==='cpu'")
        ui.capture("studio")
        wildcards(ui)
        test_controls(ui)
        test_render(ui, renders)
        test_cancellation(ui, renders, waiting)
        devices.pop()
        ui.click("[aria-label='Refresh render devices']")
        ui.wait(
            "document.querySelector('.studio-device option:checked').textContent.includes('Unavailable')"
        )
        ui.by_text("Generate image")
        ui.wait("document.querySelector('#toast').textContent.includes('unavailable')")
        assert len(renders) == 5 and not ui.js("document.querySelector('#dialog').open")
        test_other_engines(ui, scanned, sent)
        ui.click("#privacy")
        ui.by_text("Lock for session")
        ui.click("#dialogactions .primary")
        ui.wait("!document.querySelector('.studioform')")
        assert ui.app.locked
        ui.by_text("Clear session")
        ui.click("#dialogactions .danger")
        ui.wait("!document.querySelector('.studioform')")
        ui.by_text("Create studio")
        ui.wait("document.querySelector('[name=device]')?.value==='cpu'")
        assert not ui.js("document.querySelector('.display img')")
        assert ui.js("document.querySelector('.studioform textarea').value") == ""
        ui.click('[aria-label="Wildcards for prompt"]')
        assert "moonlight" not in ui.js("document.querySelector('.studio-list-editor').value")
    print(
        "Studio wildcards, components, device selection, consent, iterations, cancellation and session cleanup passed."
    )


if __name__ == "__main__":
    main()
