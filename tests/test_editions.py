"""Check the edition rehearsal with tiny local archives and inert subprocesses."""

import os
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from scripts import export
from tests import editions


class EditionChecks(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.files = {
            PurePosixPath("aether/__init__.py"): b'__version__ = "1.0.0"',
            PurePosixPath("aether/edition.py"): b"FULL = True",
            PurePosixPath("aether/planner.py"): b"",
        }

    def test_no_copy_written_for_unexpected_archive_member(self):
        archive = export.export(self.files, self.folder, "Base")
        with ZipFile(archive, "a") as bundle:
            bundle.writestr(f"{archive.stem}/tests/test_case.py", b"")
        with self.assertRaises(ValueError):
            editions.unpack(archive, self.files, "Base")
        self.assertFalse(archive.with_suffix("").exists())

    def test_rejects_personal_files_even_if_present_in_source_manifest(self):
        self.files[PurePosixPath("docs/profile.aether")] = b"synthetic"
        archive = export.export(self.files, self.folder, "Full")
        with self.assertRaises(ValueError):
            editions.unpack(archive, self.files, "Full")
        self.assertFalse(archive.with_suffix("").exists())

    def test_detects_changed_file_with_matching_size(self):
        archive = export.export(self.files, self.folder, "Full")
        self.files[PurePosixPath("aether/__init__.py")] = b'__version__ = "1.0.1"'
        with self.assertRaisesRegex(ValueError, "Source mismatch"):
            editions.unpack(archive, self.files, "Full")
        self.assertFalse(archive.with_suffix("").exists())

    def test_only_reads_regular_test_sources(self):
        for entry in (b"120000 blob abc\tlink.py", b"100644 blob abc\tsettings.json"):
            with (
                self.subTest(entry=entry),
                patch.object(editions, "git", return_value=entry + b"\0") as read,
                self.assertRaises(ValueError),
            ):
                editions.cases("ref")
            read.assert_called_once_with("ls-tree", "-z", "ref:tests")

    def test_checks_clean_edition_then_stages_only_applicable_tests(self):
        common = {"test_chat.py", "chat.test.mjs", "desktop_smoke.py"}
        sources = dict.fromkeys(common | editions.FULL_ONLY, b"")
        for edition in ("Base", "Full"):
            archive = export.export(self.files, self.folder, edition)
            root = editions.unpack(archive, self.files, edition)
            full = edition == "Full"
            self.assertEqual((root / "aether/planner.py").exists(), full)
            self.assertEqual((root / "aether/edition.py").read_text(), f"FULL = {full}")
            expected = set(sources) if full else common
            commands = []

            def capture(args, *, cwd, env, check):
                self.assertTrue(check)
                self.assertEqual(cwd, root)
                self.assertNotIn("AETHER_TEST_NETNS", env)
                self.assertNotIn("TEST_VALUE", env)
                self.assertEqual(env["QT_QPA_PLATFORM"], "offscreen")
                self.assertEqual(Path(env["HOME"]).parent, self.folder)
                staged = {path.name for path in (root / "tests").glob("*")}
                self.assertSetEqual(staged, expected if len(commands) >= 2 else set())
                commands.append(args[1:])

            with (
                patch.dict(os.environ, AETHER_TEST_NETNS="1", TEST_VALUE="local"),
                patch.object(editions.subprocess, "run", side_effect=capture),
                redirect_stdout(StringIO()),
            ):
                editions.exercise(root, edition, sources, "node", 2)

            scripts = sorted(f"tests/{name}" for name in expected if name.endswith(".mjs"))
            self.assertEqual(
                commands,
                [
                    ("-m", "aether", "--offline", "--check"),
                    ("scripts/update_guide.mjs", "--check"),
                    ("-m", "unittest", "discover", "-s", "tests", "-v"),
                    ("--test", *scripts),
                    ("-m", "tests.suite", "--offscreen", "--jobs", "2"),
                ],
            )
