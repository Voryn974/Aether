"""The scanner accepts only a tightly described grayscale image."""

import base64
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aether import label_scan
from aether.app import Workspace


class LabelScanTests(unittest.TestCase):
    @staticmethod
    def sample():
        return {"width": 32, "height": 32, "pixels": base64.b64encode(b"\xff" * 1024).decode()}

    def test_reject_invalid_rasters_before_native_code(self):
        with patch.object(label_scan, "_recognize") as read:
            for change in (
                {"width": True},
                {"height": 32.0},
                {"width": 0},
                {"width": 4096},
                {"pixels": " "},
                {"height": 31},
                {"pixels": None},
                {"name": "test"},
            ):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    label_scan.scan_label({**self.sample(), **change})
            read.assert_not_called()

    def test_no_defaults_for_missing_macros(self):
        with patch.object(
            label_scan, "_recognize", return_value=("Calories 180\nProtein 10 g", 60)
        ):
            outcome = label_scan.scan_label(self.sample())["values"]
            self.assertEqual(outcome["kcal"], 180)
            self.assertIsNone(outcome["fat"])
            self.assertIn("confidence", outcome["warnings"][0])

    def test_manual_review_works_offline_without_ocr(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Workspace(Path(tmp) / "models", isolated=True, data_root=Path(tmp) / "profile")
            try:
                values = app.dispatch(
                    "label-parse", {"text": "Serving size 1 bar\nProtein 6 g\nCalories 130"}
                )
                self.assertEqual(values["protein"], 6)
                self.assertFalse((Path(tmp) / "profile").exists())
                with patch.object(label_scan, "_recognize", side_effect=ImportError):
                    with self.assertRaisesRegex(ValueError, "OCR is unavailable"):
                        app.dispatch("label-scan", self.sample())
            finally:
                app.close()

    @unittest.skipUnless(
        importlib.util.find_spec("tesserocr"), "Install the pinned OCR wheel for recognition"
    )
    def test_blank_image_detected(self):
        with self.assertRaisesRegex(ValueError, "No text"):
            label_scan.scan_label(self.sample())


if __name__ == "__main__":
    unittest.main()
