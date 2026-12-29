"""A starting image is a private raster, never a path or embedded workflow."""

import base64
import tempfile
import unittest
from pathlib import Path

from aether.app import Workspace
from aether.genio import GenerationError
from aether.image_inputs import ImageInputs
from tests.test_appearance import _chunk, _png


def source():
    png = _png(width=7, height=5, color=2, extra=_chunk(b"tEXt", b"workflow\0private"))
    return {"confirm": True, "pixels": base64.b64encode(png).decode(), "width": 7, "height": 5}


class StartingImageTests(unittest.TestCase):
    def setUp(self):
        self.inputs = ImageInputs()

    def test_one_private_handle_and_metadata_stripping(self):
        chosen = self.inputs.choose(source())
        self.assertEqual(set(chosen), {"width", "height", "token"})
        token = chosen["token"]
        self.assertRegex(token, "^[a-f0-9]{64}$")
        self.assertEqual(self.inputs.resolve_image(token), _png(7, 5, color=2))
        fresh = self.inputs.choose(source())["token"]
        self.assertNotEqual(token, fresh)
        self.assertFalse(self.inputs.discard(token))
        with self.assertRaises(GenerationError):
            self.inputs.resolve_image(token)
        self.assertTrue(self.inputs.discard(fresh))
        with self.assertRaises(GenerationError):
            self.inputs.resolve_image(fresh)

    def test_bad_source_cannot_replace_previous_selection(self):
        original = self.inputs.choose(source())["token"]
        for change in (
            {"confirm": 1},
            {"pixels": "not a file"},
            {"pixels": None},
            {"height": 6},
            {"width": True},
            {"height": 1537},
            {"width": 0},
            {"url": "file:///"},
            {"path": "image.png"},
            {"pixels": base64.b64encode(_png() + b"extra").decode()},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.inputs.choose(source() | change)
        self.assertTrue(self.inputs.resolve_image(original))
        for invalid in ("", None, [], "file.png", "https://example.invalid"):
            with self.assertRaises(GenerationError):
                self.inputs.resolve_image(invalid)

    def test_lock_clear_close_and_dispatch(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        workspace = Workspace(tmp / "models", data_root=tmp / "prefs", offline=True)
        self.addCleanup(workspace.close)
        api = workspace.dispatch
        for action in ("image-source-clear", "clear", "lock", "close"):
            token = api("image-source", source())["token"]
            self.assertNotIn(token, str(api("state", {})))
            if action == "image-source-clear":
                self.assertEqual(api(action, {"token": token}), {"removed": True})
            elif action == "close":
                workspace.close()
            else:
                api(action, {"confirm": True})
            with self.assertRaises(GenerationError):
                workspace.image_inputs.resolve_image(token)
        self.assertFalse(any(tmp.rglob("*.png")))
