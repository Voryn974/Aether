"""Drive the real render queue against a deliberately delayed local renderer."""

import sys
from pathlib import Path
from threading import Event
from unittest.mock import patch

from aether import generation
from aether.desktop import UI
from aether.genio import Call, GenerationError
from tests.desktop_case import desktop_case
from tests.image_edit_smoke import LIBRARY, generate, source


def enqueue(ui, prompt, count):
    ui.write("#studio-prompt", prompt)
    review = generate(ui)
    assert prompt in review
    ui.click("#dialogactions .primary")
    ui.wait(f"document.querySelectorAll('.studio-job').length === {count}", 15)


def main(folder=None):
    output = {"mime": "image/png", "data": (UI / "alpine.png").read_bytes()}
    started, proceed = Event(), Event()
    prompts = []
    tokens = []

    def render(request, *args, **kwargs):
        prompt = request["prompt"]
        prompts.append(prompt)
        assert request["provider"] == "comfy"
        if len(prompts) == 1:
            return output
        if prompt == "Winter light":
            started.set()
            assert proceed.wait(120)
        token = request["options"]["initImage"]
        assert ui.app.image_inputs.resolve_image(token).startswith(b"\x89PNG")
        tokens.append(token)
        if prompt == "Snow and pines" and prompts.count(prompt) == 1:
            raise GenerationError("Synthetic device busy")
        return output

    with (
        desktop_case(capture_dir=folder, isolated=True) as ui,
        patch.object(generation, "comfy_components", return_value=LIBRARY),
        patch.object(generation, "generate", side_effect=render),
        patch.object(
            Call, "send", side_effect=AssertionError("Unexpected external call")
        ) as external,
    ):
        source(ui)
        try:
            enqueue(ui, "Winter light", 1)
            ui.wait_event(started, 12)
            enqueue(ui, "Blue reflections", 2)
            enqueue(ui, "Snow and pines", 3)
            assert len(prompts) == 2
            assert ui.js("document.querySelector('[name=comfyService]').disabled")
            assert "Snow and pines" in ui.js("document.querySelector('.studio-queue').innerText")
            ui.by_text("Pause queue")
            ui.click('[data-batch="4"] .queue-actions button')
            ui.wait("document.querySelectorAll('.studio-job')[1]?.dataset.batch==='4'")
            ui.by_text("Remove")
            ui.wait("!document.querySelector('.studio-start')")
            assert not ui.app.image_inputs._slots
            assert len(ui.app.image_inputs._leases) == 3
            ui.write("#studio-prompt", "Morning mist and soft light over the lake")
            ui.js("document.querySelector('.studio-queue').scrollIntoView({block:'start'})")
            ui.check_size()
            ui.capture("queue")
        finally:
            proceed.set()
        ui.wait(
            "!document.querySelector('.meter') && document.querySelectorAll('.studio-job').length===2",
            15,
        )
        assert len(prompts) == 2
        ui.by_text("Resume queue")
        ui.wait(
            "document.querySelector('.studio-queue')?.textContent.includes('Synthetic device busy')",
            15,
        )
        assert prompts[2:] == ["Snow and pines"]
        ui.by_text("Review retry")
        ui.wait("document.querySelector('.studio-source-review img')?.naturalWidth > 0", 15)
        assert "Snow and pines" in ui.js("document.querySelector('.studio-review').textContent")
        ui.by_text("Cancel")
        assert len(prompts) == 3
        ui.by_text("Review retry")
        ui.wait("document.querySelector('#dialog[open] .studio-review')")
        ui.by_text("Retry remaining")
        ui.wait(
            "!document.querySelector('#dialog[open]') && !document.querySelector('.studio-queue')?.textContent.includes('Review retry')"
        )
        ui.by_text("Resume queue")
        ui.wait("!document.querySelector('.studio-queue')", 20)
        assert prompts[1:] == [
            "Winter light",
            "Snow and pines",
            "Blue reflections",
            "Snow and pines",
        ]
        assert tokens[1] == tokens[-1] and len(set(tokens)) == 3
        assert (
            ui.js("document.querySelector('#studio-prompt').value")
            == "Morning mist and soft light over the lake"
        )
        assert not ui.app.image_inputs._leases and not ui.app.image_inputs._images
        assert ui.js("document.querySelectorAll('.studio-take').length") == 4
        external.assert_not_called()
    print("Local image queue, independent inputs, pause, order, failure and reviewed retry passed.")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
