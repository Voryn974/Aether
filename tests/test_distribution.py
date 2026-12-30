"""Run packaging checks in a development checkout of the repository."""

import re
import tomllib
import unittest
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

from aether import RELEASE_CANDIDATE, RELEASE_STAGE, RELEASE_VERSION, __version__
from aether.edition import FULL
from aether.updates import read_changes
from scripts import export

ROOT = Path(__file__).resolve().parents[1]


class DistributionTests(unittest.TestCase):
    def test_cli_and_release_label_identify_the_exact_candidate(self):
        import subprocess
        import sys

        label = __version__
        if RELEASE_CANDIDATE is not None:
            label += f"-rc.{RELEASE_CANDIDATE}"
            self.assertEqual(RELEASE_STAGE, f"Release candidate {RELEASE_CANDIDATE}")
        self.assertEqual(RELEASE_VERSION, label)
        actual = subprocess.check_output(
            [sys.executable, "-B", "-m", "aether", "--version"], cwd=ROOT, text=True
        )
        self.assertEqual(actual.strip(), label)

    def test_source_version_and_features_match_this_edition(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
        self.assertEqual(project["project"]["version"], __version__)
        self.assertEqual("ocr" in project["project"]["optional-dependencies"], FULL)
        for name in (
            "aether/planner.py",
            "aether/ui/workouts.js",
            "aether/tessdata/eng.traineddata",
            "companions",
            "requirements-ocr.txt",
            "docs/screenshots/full-today.png",
        ):
            self.assertEqual((ROOT / name).exists(), FULL, name)
        home = (ROOT / "aether/ui/index.html").read_text("utf-8")
        self.assertEqual('id="rail"' in home, FULL)
        self.assertEqual('id="today"' in home, FULL)
        self.assertIn('id="market"', home)
        self.assertIn('id="chat"', home)

    def test_displayed_release_matches_the_packaged_notes(self):
        latest = read_changes()[0]
        version, _, stage = latest["title"].partition(" · ")
        self.assertEqual(version, __version__)
        if RELEASE_STAGE:
            self.assertEqual(stage, RELEASE_STAGE)
        self.assertTrue(any(part["items"] for part in latest["sections"]))

    def test_every_local_document_link_and_image_resolves(self):
        pages = [
            *ROOT.glob("*.md"),
            *(ROOT / "docs").rglob("*.md"),
            *(ROOT / "companions").rglob("*.md"),
        ]
        for page in pages:
            # Ignore literal Markdown syntax in code samples.
            content = re.sub(r"```.*?```|`[^`\n]*`", "", page.read_text("utf-8"), flags=re.S)
            if not FULL:
                self.assertNotIn("<!-- full:", content)
            for link in re.findall(r"\]\(([^)\s]+)\)", content):
                url = urlsplit(link)
                if url.scheme or not url.path:
                    continue
                file = (page.parent / unquote(url.path)).resolve()
                with self.subTest(page=page.name, link=link):
                    self.assertTrue(file.is_relative_to(ROOT))
                    self.assertTrue(file.is_file(), file)

    def test_bundled_interface_has_an_exact_asset_inventory(self):
        try:
            from aether.desktop import ASSETS, UI
        except ModuleNotFoundError as exc:
            if not (exc.name or "").startswith("PySide6"):
                raise
            self.skipTest("Install the pinned desktop dependencies for this check.")
        names = {path.name for path in UI.iterdir() if path.is_file() and path.suffix != ".txt"}
        self.assertSetEqual({name for name, _ in ASSETS.values()}, names)
        for path, (name, _) in ASSETS.items():
            self.assertEqual(path, "/" if name == "index.html" else "/" + name)

    def test_export_rejects_local_state(self):
        for path in (
            ".env",
            ".git/config",
            ".aether/db.sqlite3",
            "aether/appearance.json",
            "docs/backup.aether",
            "docs/draft.aetherproject",
            "companions/android/workouts.aetherhealth",
            "aether/ui/plans.aetherproject",
            "assets/folder/session.aetherhealth",
            "aether/chat-history.json",
            "aether/projects.json",
            "aether/instructions.json",
            "aether/menu.json",
            "docs/menu.lock",
            "docs/paper-journal.json",
            "docs/paper-journal.lock",
            "tests/.env",
            "tests/local.key",
            "assets/model.gguf",
            "companions/android/local.properties",
            "companions/ios/Contents.json",
            "docs/../outside.txt",
        ):
            self.assertFalse(export._allowed(PurePosixPath(path)), path)
        path = PurePosixPath("companions/ios/AetherHealth/Assets.xcassets/Contents.json")
        self.assertTrue(export._allowed(path))
        self.assertTrue(export.only_full(path))

    def test_development_checks_are_excluded_even_from_unfiltered_trees(self):
        fixtures = (
            "tests/test_example.py",
            "companions/android/tests/ExportDataTest.java",
            "companions/android/verify.py",
            "companions/ios/Tests/ExportCoreChecks.swift",
            "aether/ui/another.test.js",
            ".github/workflows/desktop.yml",
            "scripts/release_smoke.py",
        )
        for name in fixtures:
            self.assertFalse(export._allowed(PurePosixPath(name)), name)
        data = {
            PurePosixPath("aether/__init__.py"): b'__version__ = "1.0.0"',
            PurePosixPath("aether/planner.py"): b"",
            PurePosixPath("CHANGELOG.md"): b"Release notes",
            **{PurePosixPath(name): b"must not ship" for name in fixtures},
        }
        with TemporaryDirectory() as tmp:
            for edition in ("Base", "Full"):
                with ZipFile(export.export(data, Path(tmp), edition)) as archive:
                    contents = {name.split("/", 1)[1] for name in archive.namelist()}
                    self.assertFalse(contents.intersection(fixtures))
                    self.assertIn("CHANGELOG.md", contents)
                    self.assertEqual("aether/planner.py" in contents, edition == "Full")
