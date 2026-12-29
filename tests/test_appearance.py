"""Appearance preferences use a small typed schema and a single private file."""

import base64
import json
import os
import stat
import struct
import tempfile
import unittest
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from aether import appearance, png
from aether.appearance import DEFAULTS, MAX_APPEARANCE_BODY, AppearanceStore


def _chunk(name, data=b""):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


def _png(width=1, height=1, *, color=6, extra=b"", data=None, depth=8, interlace=0):
    header = struct.pack(">IIBBBBB", width, height, depth, color, 0, 0, interlace)
    if data is None:
        data = zlib.compress(bytes(height * (1 + width * (4 if color == 6 else 3))))
    return (
        png.SIGNATURE
        + _chunk(b"IHDR", header)
        + extra
        + _chunk(b"IDAT", data[:4])
        + _chunk(b"IDAT", data[4:])
        + _chunk(b"IEND")
    )


def _custom(data):
    return {**DEFAULTS, "background": "custom", "image": base64.b64encode(data).decode("ascii")}


class AppearanceTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.directory / ".aether"
        self.path = self.root / "appearance.json"
        self.store = AppearanceStore(self.root)

    def test_read_and_reset_missing_do_not_write(self):
        self.assertEqual(self.store.read(), DEFAULTS)
        self.assertEqual(self.store.reset(), DEFAULTS)
        self.assertFalse(self.root.exists())

    def test_memory_store_is_per_instance_and_returns_detached_copies(self):
        store = AppearanceStore(None)
        self.assertIsNot(store.read(), DEFAULTS)
        payload = {**DEFAULTS, "opacity": 91}
        saved = store.save(payload)
        payload["opacity"] = 10
        saved["opacity"] = 11
        store.read()["opacity"] = 12
        self.assertEqual(store.read()["opacity"], 91)
        self.assertEqual(AppearanceStore(None).read(), DEFAULTS)
        self.assertEqual(store.reset(), DEFAULTS)
        self.assertEqual(store.read(), DEFAULTS)

    def test_roundtrip_all_modes_and_built_in_backgrounds(self):
        for mode in ("dark", "light", "semi", "transparent"):
            for name in ("alpine", "plain", "aurora", "dusk", "silk"):
                settings = {
                    **DEFAULTS,
                    "mode": mode,
                    "background": name,
                    "accent": "#89A0B9",
                    "motion": False,
                    "opacity": 10,
                    "strength": 100,
                    "blur": 24,
                }
                self.assertEqual(self.store.save(settings), settings)
                self.assertEqual(AppearanceStore(self.root).read(), settings)
        self.assertEqual(list(self.root.iterdir()), [self.path])
        self.assertEqual(json.loads(self.path.read_bytes()), settings)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(self.store.reset(), DEFAULTS)
        self.assertFalse(self.path.exists())

    def test_reject_malformed_schema_before_touching_disk(self):
        for item in (
            None,
            True,
            [],
            "settings",
            {},
            {"mode": "dark"},
            {**DEFAULTS, "key": "private"},
        ):
            with self.assertRaises(ValueError) as error:
                self.store.save(item)
            self.assertNotIn("private", str(error.exception))
        for field, values in {
            "mode": ("night", "", None, True, []),
            "background": ("https://example.invalid/img", "../local", "custom", 0, {}),
            "motion": (1, 0, None, "true"),
            "accent": ("red", "#fff", "#ffffffff", "#fe00ff\n", "#fe00ff}", None, []),
            "opacity": (9, 96, 10.0, "40", True),
            "strength": (-1, 101, True, 1.5, None),
            "blur": (-1, 25, False, 0.0, []),
            "image": (None, [], "private filename", _custom(_png())["image"]),
        }.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    self.store.save({**DEFAULTS, field: value})
        self.assertFalse(self.root.exists())

    def test_custom_png_strips_metadata_on_disk_and_in_response(self):
        metadata = _chunk(b"tEXt", b"prompt\0private") + _chunk(b"eXIf", b"private")
        expected = _custom(_png())
        self.assertEqual(self.store.save(_custom(_png(extra=metadata))), expected)
        self.assertEqual(json.loads(self.path.read_bytes()), expected)
        self.assertEqual(AppearanceStore(self.root).read(), expected)
        self.assertEqual(self.store.save(DEFAULTS), DEFAULTS)
        self.assertEqual(json.loads(self.path.read_bytes())["image"], "")
        self.store.save(expected)
        self.store.reset()
        self.assertFalse(self.path.exists())

    def test_full_size_rgb_and_rgba_wallpapers(self):
        for width, height, color in ((1920, 1200, 6), (1200, 1920, 2)):
            data = _custom(_png(width, height, color=color))
            self.assertEqual(self.store.save(data), data)
            self.assertEqual(self.store.read(), data)

    def test_reject_embedded_urls_invalid_base64_and_excessive_input(self):
        for image in (
            "",
            "data:image/png;base64,aGVsbG8=",
            "https://example.invalid",
            "⚑",
            "AA AA",
        ):
            with self.assertRaises(ValueError):
                self.store.save({**DEFAULTS, "background": "custom", "image": image})
        with (
            patch.object(appearance, "_MAX_BASE64", 16),
            patch.object(base64, "b64decode") as decode,
            self.assertRaises(ValueError),
        ):
            self.store.save(_custom(_png()))
        decode.assert_not_called()
        self.assertFalse(self.root.exists())

    def test_reject_corrupt_or_active_pngs_and_excess_pixel_data(self):
        valid = _png()
        for data in (
            b"<svg/>",
            valid[:-1],
            valid + b"trailing data",
            valid[:30] + bytes([valid[30] ^ 1]) + valid[31:],
            _png(width=0),
            _png(height=0),
            _png(width=1921),
            _png(height=1921),
            _png(1920, 1201, data=b"junk"),
            _png(depth=16),
            _png(interlace=1),
            _png(color=3),
            _png(extra=_chunk(b"acTL", bytes(8))),
            _png(extra=_chunk(b"FAKE")),
            _png(extra=_chunk(b"tEXt") * 8192),
            _png(data=zlib.compress(b"\x05" + bytes(4))),
            _png(data=zlib.compress(bytes(4))),
            _png(data=zlib.compress(bytes(1 << 20))),
            _png(data=zlib.compress(bytes(5)) + b"second payload"),
            _png(data=zlib.compress(bytes(5))[:-1]),
            _png(data=b"invalid"),
        ):
            with self.assertRaises(ValueError):
                self.store.save(_custom(data))
        self.assertFalse(self.root.exists())

    def _refuse_unrecognized_entry(self):
        self.assertEqual(self.store.read(), DEFAULTS)
        for action in (lambda: self.store.save(DEFAULTS), self.store.reset):
            with self.assertRaises(ValueError) as error:
                action()
            self.assertNotIn(str(self.root), str(error.exception))

    def test_malformed_or_unrelated_file_is_ignored_and_never_clobbered(self):
        self.store.save(DEFAULTS)
        settings = json.dumps({**DEFAULTS, "mode": "light"}).encode()
        for data in (
            b"unrelated private file",
            settings[:-1],
            settings[:-1] + b',"mode":"dark"}',
            settings.replace(b'"alpine"', b'"custom"'),
            settings.replace(b'"light"', b'"invalid"'),
            settings.replace(b'"light"', b"[" * 4096 + b"]" * 4096),
            settings.replace(b'"light"', b'"\xff"'),
        ):
            self.path.write_bytes(data)
            self._refuse_unrecognized_entry()
            self.assertEqual(self.path.read_bytes(), data)
        with self.path.open("wb") as stream:
            stream.truncate(MAX_APPEARANCE_BODY + 1)
        self._refuse_unrecognized_entry()
        self.assertEqual(self.path.stat().st_size, MAX_APPEARANCE_BODY + 1)

    def test_unexpected_directory_not_replaced(self):
        self.path.mkdir(parents=True)
        self._refuse_unrecognized_entry()
        self.assertTrue(self.path.is_dir())

    def test_preexisting_hard_link_not_read_or_replaced(self):
        self.store.save({**DEFAULTS, "mode": "light"})
        copy = self.directory / "copy"
        try:
            copy.hardlink_to(self.path)
        except OSError:
            self.skipTest("Hard links unavailable")
        self._refuse_unrecognized_entry()
        self.assertTrue(self.path.samefile(copy))

    def test_linked_file_or_directory_not_followed(self):
        original = self.directory / "original"
        settings = {**DEFAULTS, "mode": "light"}
        AppearanceStore(original).save(settings)
        try:
            self.root.symlink_to(original, target_is_directory=True)
        except OSError:
            self.skipTest("Symbolic links unavailable")
        self._refuse_unrecognized_entry()
        self.assertTrue(self.root.is_symlink())
        self.root.unlink()
        self.root.mkdir()
        self.path.symlink_to(original / self.path.name)
        self._refuse_unrecognized_entry()
        self.assertTrue(self.path.is_symlink())
        self.assertEqual(AppearanceStore(original).read(), settings)

    @unittest.skipUnless(os.name == "posix", "POSIX entry and mode checks")
    def test_reject_fifo_and_unsafe_permissions(self):
        self.root.mkdir()
        os.mkfifo(self.path, 0o600)
        self._refuse_unrecognized_entry()
        self.path.unlink()
        self.store.save({**DEFAULTS, "mode": "light"})
        self.path.chmod(0o644)
        self._refuse_unrecognized_entry()
        self.path.chmod(0o600)
        self.root.chmod(0o770)
        self._refuse_unrecognized_entry()

    def test_atomic_replace_failure_keeps_previous_preferences_and_no_temporary_copy(self):
        previous = self.store.save({**DEFAULTS, "mode": "light"})
        with (
            patch.object(os, "replace", side_effect=OSError("sensitive path")),
            self.assertRaises(ValueError) as error,
        ):
            self.store.save(_custom(_png()))
        self.assertNotIn("sensitive", str(error.exception))
        self.assertEqual(self.store.read(), previous)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_parallel_writes_leave_one_complete_file(self):
        values = [{**DEFAULTS, "opacity": i} for i in range(50, 66)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(self.store.save, values)), values)
        self.assertIn(AppearanceStore(self.root).read(), values)
        self.assertEqual(list(self.root.iterdir()), [self.path])


if __name__ == "__main__":
    unittest.main()
