"""Exercise paused model cards, approval and file sets through the real desktop UI."""

import json
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

from aether import models
from aether.genio import Call
from tests.desktop_case import desktop_case
from tests.test_checkpoint_import import checkpoint
from tests.test_model_download import BLOCK, BODY, NAME, suffix
from tests.test_models import REPO, REV, Response, sibling, snapshot

SD = "stable-diffusion-v1-5/stable-diffusion-v1-5"
EXTRA = "Example/Second-Chat"
FILES = {
    REPO: (NAME, BODY),
    EXTRA: ("second.gguf", BODY),
    SD: ("v1-5-pruned-emaonly.safetensors", checkpoint()),
}


class Stub:
    """Keep the first chat request alive for Stop, then ignore its first Range."""

    def __init__(self):
        self.waiting = threading.Event()
        self.lookups = []
        self.transfers = []
        self.ignore_next_range = True

    def open(self, url, cancelled, *, offset=0):
        for repo, (name, body) in FILES.items():
            api = f"https://huggingface.co/api/models/{repo}"
            if url in (api + "?blobs=true", api + "/revision/" + REV + "?blobs=true"):
                self.lookups.append(url)
                kind = "text-to-image" if repo == SD else "text-generation"
                info = snapshot(sibling(name, body), id=repo, pipeline_tag=kind)
                return Response(json.dumps(info).encode())
            if url != f"https://huggingface.co/{repo}/resolve/{REV}/{name}":
                continue
            self.transfers.append((repo, offset))
            if offset:
                if self.ignore_next_range:
                    self.ignore_next_range = False
                    return Response(body)
                return suffix(offset, body)
            if repo != REPO:
                return Response(body[:4096], **{"Content-Length": str(len(body))})

            class WaitForStop(Response):
                def read(inner, size):
                    if not inner.tell():
                        return super().read(size)
                    self.waiting.set()
                    deadline = time.monotonic() + 15
                    while time.monotonic() < deadline and not cancelled():
                        time.sleep(0.01)
                    assert cancelled(), "Stop was not received"
                    raise TimeoutError

            return WaitForStop(body)
        raise AssertionError("Unexpected network request")


def request_file(ui, repo):
    ui.write('[aria-label="Hugging Face repository"]', repo)
    ui.by_text("Look up")
    if not ui.app.downloads:
        ui.by_text("Enable & look up")
    ui.by_text("Download")
    ui.wait(
        "document.querySelector('#dialog[open] #dialogtitle')?.textContent==='Download this file?'"
    )
    ui.click("#dialogactions .primary")


def review_resume(ui):
    ui.by_text("Review resume")
    ui.by_text("Check revision")
    ui.wait(
        "document.querySelector('#dialog[open] #dialogtitle')?.textContent==='Resume this download?'"
    )
    assert "remaining" in ui.js("document.querySelector('#dialogbody').textContent")
    assert REV in ui.js("document.querySelector('#dialogbody').textContent")


def run():
    capture = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    service = Stub()
    with (
        patch.object(models, "_open", side_effect=service.open),
        patch.object(models, "_tool", return_value=None),
        patch.object(Call, "send", side_effect=AssertionError("Unexpected provider")) as provider,
        desktop_case(capture_dir=capture) as ui,
    ):
        ui.click("#models")
        request_file(ui, REPO)
        ui.wait_event(service.waiting)
        ui.click("#library .meter button")
        ui.by_text("Review in Installed")
        ui.wait("document.querySelector('#library .setup-review progress')")
        assert "1 MiB of 2 MiB saved" in ui.js("document.querySelector('#library').textContent")
        assert service.transfers == [(REPO, 0)]
        assert not ui.app.hub.inventory()
        ui.check_size()
        ui.capture("paused")

        ui.by_text("Review resume")
        ui.by_text("Cancel")
        assert len(service.lookups) == 1
        review_resume(ui)
        assert "/revision/" + REV in service.lookups[-1]
        ui.capture("approve")
        ui.by_text("Cancel")
        assert len(service.transfers) == 1
        review_resume(ui)
        ui.click("#dialogactions .primary")
        ui.wait("document.querySelector('#toast').textContent.includes('could not resume')")
        ui.wait("!document.querySelector('#library .meter')")
        assert service.transfers == [(REPO, 0), (REPO, BLOCK)]
        assert ui.app.hub.partials()[0]["received"] == BLOCK
        review_resume(ui)
        ui.click("#dialogactions .primary")
        ui.wait("document.querySelector('#library').textContent.includes('Start & test')")
        assert service.transfers[-1] == (REPO, BLOCK)
        assert not ui.app.hub.partials()
        assert Path(ui.app.hub.inventory()[0]["path"]).read_bytes() == BODY

        # A stopped set must review the remaining bytes, even for a required file.
        ui.by_text("File sets")
        ui.by_text("Review downloads")
        ui.by_text("Check files")
        ui.wait("document.querySelector('#dialog[open] .setup-review')")
        ui.click("#dialogactions .primary")
        ui.wait("document.querySelector('.setup-file')?.textContent.includes('Paused')")
        ui.by_text("Review downloads")
        ui.by_text("Check files")
        ui.wait("document.querySelector('#dialog[open] .setup-review progress')")
        assert "Resume" in ui.js("document.querySelector('#dialogactions .primary').textContent")
        assert service.transfers[-1] == (SD, 0)
        ui.click("#dialogactions .primary")
        ui.wait("document.querySelector('.model-setup').textContent.includes('Files ready')")
        assert service.transfers[-1] == (SD, 4096)
        assert len(ui.app.hub.inventory()) == 2

        ui.by_text("Browse")
        request_file(ui, EXTRA)
        ui.by_text("Review in Installed")
        ui.by_text("Discard")
        ui.by_text("Cancel")
        assert len(ui.app.hub.partials()) == 1
        before = (service.lookups.copy(), service.transfers.copy())
        ui.by_text("Discard")
        ui.by_text("Discard download")
        ui.wait("!document.querySelector('#library .setup-review')")
        assert not ui.app.hub.partials()
        assert len(ui.app.hub.inventory()) == 2
        assert (service.lookups, service.transfers) == before
        provider.assert_not_called()


if __name__ == "__main__":
    run()
