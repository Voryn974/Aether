"""Validate release inputs and immutability without writing to GitHub."""

import hashlib
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts import stage_release as stage


class StagingTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.zip = self.folder / "payload.zip"
        self.sha = "3" * 40
        self.repo = "owner/project"
        self.run = {
            "path": ".github/workflows/desktop.yml",
            "conclusion": "success",
            "event": "workflow_dispatch",
            "head_branch": "main",
            "head_sha": self.sha,
            "head_repository": {"full_name": self.repo},
        }
        self.assets = [
            {
                "expired": False,
                "id": index + 1,
                "size_in_bytes": 12345,
                "digest": "sha256:" + "a" * 64,
                "name": "Aether-" + item,
            }
            for index, item in enumerate(
                f"{edition}-{system}"
                for edition in ("Base", "Full")
                for system in ("windows-2025", "ubuntu-24.04", "macos-15-intel")
            )
        ]
        self.api = self.enterContext(patch.object(stage, "_api", side_effect=self.mock_api))

    def mock_api(self, path):
        return {"artifacts": self.assets} if path.endswith("/artifacts") else self.run

    def test_approved_outcome_and_no_stale_or_pr_artifacts(self):
        self.assertEqual(len(stage._artifacts("123", self.sha, self.repo)), 6)
        for key, value in (
            ("path", ".github/workflows/other.yml"),
            ("head_branch", "topic"),
            ("head_sha", "b" * 40),
            ("event", "pull_request"),
            ("head_repository", {"full_name": "someone/fork"}),
            ("conclusion", "failure"),
        ):
            with (
                self.subTest(key=key),
                patch.dict(self.run, {key: value}),
                self.assertRaises(ValueError),
            ):
                stage._artifacts("12", self.sha, self.repo)

    def test_incomplete_or_inconsistent_build_sets(self):
        for ids in ("", "2;invalid", "12,,13", "12,13"):
            with self.assertRaises(ValueError):
                stage._artifacts(ids, self.sha, self.repo)
        with patch.dict(self.assets[0], expired=True), self.assertRaises(ValueError):
            stage._artifacts("12", self.sha, self.repo)
        with (
            patch.dict(self.assets[-1], name="Aether-Full-macos-26"),
            self.assertRaises(ValueError),
        ):
            stage._artifacts("12", self.sha, self.repo)
        self.assets.pop()
        with self.assertRaises(ValueError):
            stage._artifacts("12", self.sha, self.repo)

    def test_decode_only_expected_names_with_matching_digest(self):
        with zipfile.ZipFile(self.zip, "w") as archive:
            archive.writestr("sample.dmg", b"sample")
        digest = "sha256:" + stage._digest(self.zip)
        for names, signature in (({"sample.exe"}, digest), ({"sample.dmg"}, "sha256:abcd")):
            with self.assertRaises(ValueError):
                stage._unpack(self.zip, self.folder, names, signature)
        self.assertFalse((self.folder / "sample.dmg").exists())
        stage._unpack(self.zip, self.folder, {"sample.dmg"}, digest)
        self.assertEqual((self.folder / "sample.dmg").read_bytes(), b"sample")
        with zipfile.ZipFile(self.zip, "w") as archive:
            archive.writestr("sample.dmg", b"sample")
            archive.writestr("../unexpected", b"other")
        with self.assertRaises(ValueError):
            stage._unpack(
                self.zip, self.folder, {"sample.dmg"}, "sha256:" + stage._digest(self.zip)
            )

    def test_require_matching_draft_and_never_overwrite(self):
        digest = hashlib.sha256(b"payload").hexdigest()
        want = {"file": digest, "second": "a" * 64}
        release = {
            "draft": True,
            "tag_name": "v1.0.0",
            "assets": [{"name": "file", "digest": "sha256:" + digest, "state": "uploaded"}],
        }
        self.assertEqual(stage._pending(release, "v1.0.0", want), ["second"])
        for value in ({"draft": False}, {"tag_name": "v2"}, {"assets": [{"name": "other"}]}):
            with self.assertRaises(ValueError):
                stage._pending(release | value, "v1.0.0", want)
        release["assets"][0]["digest"] = "sha256:" + "b" * 64
        with self.assertRaises(ValueError):
            stage._pending(release, "v1.0.0", want)

    def test_local_execution_never_contacts_github(self):
        with patch.dict(os.environ, clear=True), self.assertRaises(ValueError):
            stage.main()
        self.api.assert_not_called()
