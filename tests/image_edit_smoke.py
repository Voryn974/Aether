"""Exercise Studio editing controls through the real Qt bridge with synthetic services."""

import sys
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest

from aether import comfy_edits, generation
from aether.desktop import UI
from aether.genio import Call, GenerationError
from tests.desktop_case import desktop_case
from tests.instructions_smoke import choose


def item(uid, filename, family="sd15"):
    return {"id": uid, "label": filename, "family": family}


MODEL = "landscape.safetensors"
LORA = "2" * 64
CONTROL = "3" * 64
UPSCALE = "4" * 64
LIBRARY = {
    "checkpoints": [item(MODEL, MODEL)],
    "loras": [item(LORA, "watercolor.safetensors")],
    "vae": [],
}
TOOLS = {
    "controlnet": [item(CONTROL, "pose.safetensors")],
    "upscale_models": [item(UPSCALE, "restoration.safetensors")],
}


def generate(ui):
    ui.click("[name=generate]")
    ui.wait("document.querySelector('#dialog[open] .studio-review')", 10)
    return ui.js("document.querySelector('.studio-review').textContent")


def capture(ui, name):
    QTest.qWait(420)
    ui.capture(name)


def approve(ui):
    ui.click("#dialogactions .primary")
    ui.wait(
        "!document.querySelector('#dialog').open && !document.querySelector('.meter') && document.querySelector('.display img')",
        15,
    )


def source(ui):
    if ui.js("!!document.getElementById('rail')"):
        ui.click("#rail [data-screen=chat]")
    ui.by_text("Create studio")
    choose(ui, ".studioform select", "comfy")
    ui.by_text("Connect ComfyUI")
    ui.wait("document.querySelector('.scan select')?.value==='landscape.safetensors'")
    ui.write(".studioform textarea", "Snowy peaks reflected in a blue lake")
    generate(ui)
    approve(ui)
    ui.by_text("Use as input")
    ui.wait("document.querySelector('.studio-start img')?.naturalWidth>0", 20)
    ui.by_text("Match aspect ratio")
    ui.click("#studio-edit summary")
    ui.wait("document.querySelector('#studio-edit').open")


def paint(ui):
    ui.click("[data-edit=mask]")
    ui.wait("document.querySelector('.edit-canvas')?.offsetWidth>100")
    ui.click("#studio-use-mask")
    ui.wait("document.querySelector('#dialog-status').textContent.includes('Paint')")
    ui.js("""{
      const target=document.querySelector(".edit-canvas");
      const r=target.getBoundingClientRect();
      const points=[[.22,.55],[.28,.49],[.35,.46],[.42,.5],[.46,.52],[.49,.55],[.53,.53],[.57,.55],[.54,.59],[.41,.58],[.3,.56],[.26,.56]];
      for(const [i,[x,y]] of points.entries()) target.dispatchEvent(new PointerEvent(i===0?"pointerdown":i===points.length-1?"pointerup":"pointermove", {pointerId:8,clientX:r.x+x*r.width,clientY:r.y+y*r.height}));
    }""")
    ui.by_text("Undo")
    ui.by_text("Redo")
    capture(ui, "mask")
    ui.check_size()
    ui.window.resize(720, 580)
    ui.wait("window.innerWidth<=720")
    ui.check_size()
    ui.wait(
        "document.querySelector('.edit-board').getBoundingClientRect().right<=innerWidth && document.querySelector('.edit-canvas').offsetWidth<innerWidth"
    )
    capture(ui, "mask-small")
    ui.window.resize(1380, 900)
    ui.wait("window.innerWidth>=1380")
    ui.click("#studio-use-mask")
    ui.wait(
        "!document.querySelector('#dialog').open && document.querySelector('#studio-edit img')", 15
    )
    assert "Inpaint" in generate(ui)
    ui.click("#close")


def timing(ui):
    ui.click(".adapters summary")
    ui.by_text("Add LoRA")
    ui.click(".edit-lora summary")
    ui.write("[name=loraTrigger]", "painted wash")
    ui.by_text("Insert")
    assert ui.js("document.querySelector('.studioform textarea').value.endsWith('painted wash')")
    ui.click("[name=loraTiming]")
    ui.write("[name=first]", "2")
    ui.write("[name=last]", "4")


def guides(ui, sent, scan):
    ui.by_text("Scan edit models")
    ui.wait("document.querySelector('#studio-edit').textContent.includes('1 ControlNet')")
    assert scan.call_count == 1
    ui.by_text("Add guide")
    ui.by_text("Draw pose")
    ui.wait("document.querySelector('#studio-use-pose')")
    ui.by_text("Reach")
    ui.js(
        "document.querySelector('.edit-canvas').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',shiftKey:true}))"
    )
    ui.capture("pose")
    ui.click("#studio-use-pose")
    ui.wait("document.querySelector('.edit-guide img')?.naturalWidth>0")
    ui.write("[name=guideStrength]", "0.65")
    ui.write("[name=guideTo]", "80")
    ui.js("document.querySelector('.edit-guide').scrollIntoView({block:'center'})")
    ui.capture("guide")
    review = generate(ui)
    assert "Pose" in review and "steps 2–4" in review
    assert ui.js("document.querySelector('#dialogactions .primary').disabled")
    ui.capture("guide-review")
    ui.click("[name=confirmGuides]")
    ui.by_text("Cancel")
    assert sent.call_count == 1
    generate(ui)
    assert not ui.js("document.querySelector('[name=confirmGuides]').checked")
    ui.click("[name=confirmGuides]")
    approve(ui)
    request = sent.call_args.args[0]
    opts = request["options"]
    assert opts["loras"] == [{"id": LORA, "weight": 1}]
    edit = opts["edit"]
    assert edit["confirmGuides"] is True
    assert edit["timings"] == [{"id": LORA, "first": 2, "last": 4}]
    guide = edit["guides"][0]
    assert guide["kind"] == "pose" and guide["model"] == CONTROL
    assert guide["strength"] == 0.65 and guide["end"] == 0.8
    assert len({opts["initImage"], edit["mask"], guide["image"]}) == 3
    original = ui.app.image_inputs._slots
    assert {opts["initImage"], edit["mask"], guide["image"]}.isdisjoint(original.values())
    return original["mask"], original["guide1"]


def extend(ui):
    ui.click('[data-edit="expand"]')
    ui.write('[name="pad-left"]', "96")
    ui.write('[name="pad-top"]', "64")
    ui.js("document.querySelector('#studio-edit').scrollIntoView({block:'start'})")
    ui.check_size()
    ui.capture("extend")
    text = generate(ui)
    assert "Outpaint" in text and "Left 96" in text and "Top 64" in text
    ui.click("#close")


def finish(ui, sent):
    ui.click("[data-edit=finish]")
    ui.wait("!document.querySelector('.studioform textarea')")
    choose(ui, "[name=editScale]", "2")
    choose(ui, "[name=editUpscaler]", UPSCALE)
    ui.write("[name=clean]", "25")
    ui.write("[name=sharp]", "60")
    ui.js("document.querySelector('#studio-edit').scrollIntoView({block:'center'})")
    ui.capture("finish")
    review = generate(ui)
    assert "restoration.safetensors" in review
    assert "painted wash" not in review and "pose.safetensors" not in review
    approve(ui)
    request = sent.call_args.args[0]
    assert request["model"] == "image-finish"
    opts = request["options"]
    assert set(opts) == {"initImage", "width", "height", "edit"}
    assert opts["edit"] == {
        "scale": 2,
        "clean": 0.25,
        "sharp": 0.6,
        "upscaler": UPSCALE,
        "finishOnly": True,
    }


def main(folder=None):
    data = {"mime": "image/png", "data": (UI / "alpine.png").read_bytes()}
    with (
        desktop_case(capture_dir=folder, isolated=True) as ui,
        patch.object(generation, "comfy_components", return_value=LIBRARY),
        patch.object(comfy_edits, "scan", return_value=TOOLS) as scan,
        patch.object(generation, "generate", return_value=data) as sent,
        patch.object(
            Call, "send", side_effect=AssertionError("Unexpected service request")
        ) as external,
    ):

        def check_inputs(request, *args, **kwargs):
            opts = request["options"]
            edit = opts.get("edit", {})
            tokens = [opts.get("initImage"), edit.get("mask")]
            tokens.extend(guide["image"] for guide in edit.get("guides", []))
            for token in filter(None, tokens):
                assert ui.app.image_inputs.resolve_image(token).startswith(b"\x89PNG")
            return data

        sent.side_effect = check_inputs
        source(ui)
        paint(ui)
        timing(ui)
        assert scan.call_count == 0
        mask, guide = guides(ui, sent, scan)
        extend(ui)
        finish(ui, sent)
        ui.by_text("Reset edits")
        ui.wait(
            "document.querySelector('.studioform textarea') && !document.querySelector('.edit-guide')"
        )
        for token in [mask, guide]:
            try:
                ui.app.image_inputs.resolve_image(token)
            except GenerationError:
                pass
            else:
                raise AssertionError("The previous edit token should have been released")
        assert sent.call_count == 3
        assert not ui.app.image_inputs._leases
        external.assert_not_called()
    print("Studio edit review, undo, pose guides, timing, finish and cleanup passed.")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
