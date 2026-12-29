"""Native installers must preserve the reviewed edition and avoid user state."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import installers


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source, self.target = self.root / "source", self.root / "target"
        for folder in (self.source, self.target):
            folder.mkdir()
            (folder / "application").write_bytes(b"version one")

    def test_an_inserted_file_or_modified_byte_is_rejected(self):
        (self.target / "unins000.dat").write_bytes(b"records")
        with self.assertRaises(ValueError):
            installers._match(self.source, self.target)
        installers._match(self.source, self.target, allow_uninstaller=True)
        (self.target / "application").write_bytes(b"version two")
        with self.assertRaises(ValueError):
            installers._match(self.source, self.target, allow_uninstaller=True)

    @unittest.skipIf(os.name == "nt", "Requires symbolic link creation.")
    def test_symbolic_links_are_compared_by_target(self):
        (self.source / "alias").symlink_to("application")
        (self.target / "alias").symlink_to("../source/application")
        with self.assertRaises(ValueError):
            installers._match(self.source, self.target)

    def test_install_checks_never_start_setup_on_a_developer_desktop(self):
        with (
            patch.dict(os.environ, {"GITHUB_ACTIONS": "false"}),
            patch.object(installers, "_run") as run,
        ):
            with self.assertRaisesRegex(ValueError, "disposable"):
                installers._windows(
                    self.source,
                    self.root,
                    "Base",
                    "1.0.0",
                    self.root,
                    self.source / "application",
                    True,
                )
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0], self.source / "application")

    def test_each_edition_has_its_own_launcher(self):
        for edition in ("Base", "Full"):
            app = f"/opt/aether-{edition.lower()}/Aether/Aether"
            entry = installers._desktop_entry(edition)
            self.assertIn("Name=Aether " + edition, entry)
            self.assertIn(f"Exec={app}\n", entry)
            self.assertIn(f"Exec={app} --offline\n", entry)
