"""Memory-only lifetimes and limits for immutable Studio queue references."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aether.app import Workspace
from aether.genio import GenerationError
from aether.image_inputs import ImageInputs
from tests.test_image_inputs import source


class ImageLeaseTests(unittest.TestCase):
    def setUp(self):
        self.store = ImageInputs()
        self.tokens = [
            self.store.choose(source() | {"slot": slot})["token"]
            for slot in ("source", "mask", "guide1", "guide2", "guide3")
        ]

    def pin(self, tokens):
        return self.store.lease({"action": "pin", "tokens": tokens})

    def test_each_batch_holds_immutable_pixels_after_changes(self):
        original = [self.store.resolve_image(t) for t in self.tokens]
        first, second = self.pin(self.tokens), self.pin(self.tokens)
        self.assertNotEqual(first["lease"], second["lease"])
        self.assertTrue(set(first["tokens"]).isdisjoint(second["tokens"]))
        self.store.choose(source())
        self.assertFalse(self.store.discard(self.tokens[0]))
        self.assertTrue(self.store.discard(self.tokens[1]))
        for i, pin in enumerate(first["tokens"]):
            self.assertIs(self.store.resolve_image(pin), original[i])
            self.assertFalse(self.store.discard(pin))
        release = {"action": "release", "lease": first["lease"]}
        self.assertTrue(self.store.lease(release)["released"])
        self.assertFalse(self.store.lease(release)["released"])
        for pin in first["tokens"]:
            with self.assertRaises(GenerationError):
                self.store.resolve_image(pin)
        self.assertEqual([self.store.resolve_image(t) for t in second["tokens"]], original)
        self.store.clear()
        self.assertFalse(
            self.store.lease({"action": "check", "lease": second["lease"]})["available"]
        )

    def test_oversize_or_unknown_batch_keeps_previous_images(self):
        with patch(
            "aether.image_inputs._QUEUE_LIMIT", len(self.store.resolve_image(self.tokens[0]))
        ):
            first = self.pin([self.tokens[0]])
            self.pin([self.tokens[0]])
            with self.assertRaisesRegex(ValueError, "free space"):
                self.pin(self.tokens)
            self.assertTrue(
                self.store.lease({"action": "check", "lease": first["lease"]})["available"]
            )
        for tokens in ([], [self.tokens[1]] * 2, ["b" * 64], [None], {}, [self.tokens[0], True]):
            with self.subTest(tokens=tokens), self.assertRaises(ValueError):
                self.pin(tokens)
        with self.assertRaises(ValueError):
            self.store.choose(source() | {"slot": "https://example.invalid/"})
        self.assertTrue(all(self.store.resolve_image(t) for t in self.tokens))

    def test_workspace_does_not_return_handles_in_state_and_lock_invalidates_queue(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = Workspace(root / "models", data_root=root / "profile", offline=True)
        self.addCleanup(app.close)
        token = app.dispatch("image-source", source())["token"]
        ref = app.dispatch("image-lease", {"action": "pin", "tokens": [token]})
        pin = ref["tokens"][0]
        self.assertNotIn(pin, str(app.dispatch("state", {})))
        self.assertTrue(app.image_inputs.resolve_image(pin))
        app.dispatch("lock", {"confirm": True})
        with self.assertRaises(GenerationError):
            app.image_inputs.resolve_image(pin)
        self.assertFalse(any(root.rglob("*.png")))
