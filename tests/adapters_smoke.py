"""Use the installed desktop library to browse and approve one offline fixture."""

import json
from unittest.mock import patch

from aether import models
from tests.desktop_case import desktop_case
from tests.test_image_controls import LORA
from tests.test_models import Response, sibling, snapshot


def run():
    repo = "latent-consistency/lcm-lora-sdv1-5"
    card = snapshot(
        sibling("pytorch_lora_weights.safetensors", LORA),
        sibling("vae.safetensors", LORA),
        id=repo,
        pipeline_tag="text-to-image",
    )
    with (
        patch.object(
            models,
            "_open",
            side_effect=[
                Response(json.dumps(card).encode()),
                Response(LORA),
                Response(json.dumps([{"id": repo, "tags": ["lora"]}]).encode()),
            ],
        ) as opened,
        desktop_case() as ui,
    ):
        ui.click("#models")
        ui.wait('document.querySelector("#library .model")')
        ui.by_text("LoRAs")
        ui.wait('document.querySelector("#library").innerText.includes("LCM · SD 1.5")')
        ui.check_size()
        ui.by_text("FLUX.1")
        assert ui.js('document.querySelectorAll("#library .model").length') == 2
        ui.by_text("All")
        ui.by_text("View LoRAs")
        ui.wait('document.querySelector("#dialog").open')
        assert repo in ui.js('document.querySelector("#dialogbody").textContent')
        opened.assert_not_called()
        ui.by_text("Enable & look up")
        ui.wait('document.querySelector("#library .filename")')
        assert opened.call_count == 1
        assert ui.js('document.querySelectorAll("#library .filename").length') == 1
        ui.by_text("Download")
        ui.wait('document.querySelector("#dialog").open')
        assert opened.call_count == 1
        ui.click("#dialogactions .primary")
        ui.wait('document.querySelector("#library").innerText.includes("Use in studio")')
        assert opened.call_count == 2
        assert ui.app.hub.inventory()[0]["category"] == "loras"
        ui.by_text("All LoRAs")
        ui.write("#library .lookup input", "watercolor")
        ui.click("#library .lookup button")
        ui.wait('document.querySelector("#dialog").open')
        assert "watercolor" in ui.js('document.querySelector("#dialogbody").textContent')
        assert opened.call_count == 2
        ui.click("#dialogactions .primary")
        ui.wait('document.querySelector("#library").innerText.includes("Results for")')
        assert repo in ui.js('document.querySelector("#library").textContent')
        assert opened.call_count == 3
        ui.by_text("LoRA catalog")
        ui.by_text("Hardware")
        ui.click("#library .comfy-guide summary")
        ui.wait('document.querySelector("#library .comfy-guide").innerText.includes("127.0.0.1")')
        ui.check_size()
        ui.by_text("LoRAs")
        ui.by_text("Use in studio")
        ui.wait('document.querySelector(".studioform")')
        ui.check_size()


if __name__ == "__main__":
    run()
