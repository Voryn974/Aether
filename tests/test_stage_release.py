"""Validate release inputs and immutability without writing to GitHub."""

import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path, PurePosixPath
from unittest.mock import patch

from scripts import stage_release as stage


class StagingTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.zip = self.folder / "payload.zip"
        self.sha = "3" * 40
        self.repo = "owner/project"
        self.tag = "v0.3.0"
        self.draft = {
            "id": 42,
            "url": f"https://api.github.com/repos/{self.repo}/releases/42",
            "draft": True,
            "prerelease": False,
            "tag_name": self.tag,
            "target_commitish": self.sha,
            "assets": [],
        }
        self.view = {
            "apiUrl": self.draft["url"],
            "isDraft": True,
            "isPrerelease": False,
            "tagName": self.tag,
            "targetCommitish": self.sha,
        }
        self.pages = [[self.draft]]
        self.refs = []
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
        if path == "releases/42":
            return self.draft
        if path.startswith("releases?per_page=100&page="):
            return self.pages[int(path.rsplit("=", 1)[1]) - 1]
        if path == f"git/matching-refs/tags/{self.tag}":
            return self.refs
        if path == "git/tags/" + "a" * 40:
            return {"object": {"type": "commit", "sha": self.sha}}
        return {"artifacts": self.assets} if path.endswith("/artifacts") else self.run

    def test_branch_and_version_select_only_the_matching_release_channel(self):
        main, rc = "refs/heads/main", "refs/heads/release/1.0"
        with patch.object(stage, "__version__", "1.0.0"):
            with patch.object(stage, "RELEASE_CANDIDATE", 1):
                self.assertEqual(stage._release_target(rc, "1.0.0"), ("release/1.0", "v1.0.0-rc.1"))
                for ref in (main, "refs/tags/v1.0.0-rc.1", "refs/heads/release/1.1", ""):
                    with self.subTest(ref=ref), self.assertRaises(ValueError):
                        stage._release_target(ref, "1.0.0")
                with self.assertRaises(ValueError):
                    stage._release_target(rc, "1.0.1")
            with patch.object(stage, "RELEASE_CANDIDATE", None):
                self.assertEqual(stage._release_target(main, "1.0.0"), ("main", "v1.0.0"))
                with self.assertRaises(ValueError):
                    stage._release_target(rc, "1.0.0")
            with patch.object(stage, "RELEASE_CANDIDATE", 0), self.assertRaises(ValueError):
                stage._release_target(rc, "1.0.0")

    def test_prerelease_rejects_main_artifacts_and_stable_drafts(self):
        branch = "release/1.0"
        with self.assertRaises(ValueError):
            stage._artifacts("123", self.sha, self.repo, branch=branch)
        self.run["head_branch"] = branch
        self.assertEqual(len(stage._artifacts("123", self.sha, self.repo, branch=branch)), 6)
        with self.assertRaises(ValueError):
            stage._artifacts("123", self.sha, self.repo)
        self.tag = self.draft["tag_name"] = self.view["tagName"] = "v1.0.0-rc.1"
        with patch.object(stage.subprocess, "check_output") as lookup:
            with self.assertRaises(ValueError):
                stage._draft(self.repo, 42, self.tag, self.sha)
            lookup.assert_not_called()
            self.draft["prerelease"] = True
            lookup.return_value = json.dumps(self.view)
            with self.assertRaises(ValueError):
                stage._draft(self.repo, 42, self.tag, self.sha)
            lookup.return_value = json.dumps(self.view | {"isPrerelease": True})
            self.assertEqual(stage._draft(self.repo, 42, self.tag, self.sha), self.draft)

    def test_candidate_checksums_cover_original_installers_sources_and_changelog(self):
        self._check_manifest("1.0.0-rc.2")

    def test_stable_checksums_cover_original_installers_sources_and_changelog(self):
        self._check_manifest("1.0.0")

    def _check_manifest(self, label):
        files = {
            PurePosixPath("aether/__init__.py"): b'__version__ = "1.0.0"',
            PurePosixPath("aether/planner.py"): b"# Full",
            PurePosixPath("CHANGELOG.md"): b"# Notes",
        }
        archives, payloads = {}, {}
        for item in self.assets:
            _, edition, runner = item["name"].split("-", 2)
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, "w") as bundle:
                for suffix in stage.SUFFIXES[runner]:
                    name = f"Aether-{edition}-1.0.0-{suffix}"
                    payload = name.encode()
                    payloads[name.replace("1.0.0", label)] = payload
                    bundle.writestr(name, payload)
            archives[str(item["id"])] = stream.getvalue()
            item["digest"] = "sha256:" + hashlib.sha256(stream.getvalue()).hexdigest()

        def download(command, *, stdout, check):
            self.assertTrue(check)
            stdout.write(archives[command[-1].split("/")[-2]])

        artifacts = stage._artifacts("123", self.sha, self.repo)
        with (
            patch.object(stage.export, "snapshot", return_value=files),
            patch.object(stage.subprocess, "run", side_effect=download),
        ):
            manifest = stage._collect(self.folder, "1.0.0", artifacts, self.sha, label=label)
        sums = f"Aether-{label}-SHA256SUMS.txt"
        payloads[f"Aether-{label}-CHANGELOG.md"] = files[PurePosixPath("CHANGELOG.md")]
        for filename, payload in payloads.items():
            self.assertEqual((self.folder / filename).read_bytes(), payload)
        sources = {f"Aether-{ed}-{label}-source.zip" for ed in stage.EDITIONS}
        self.assertEqual(set(manifest), set(payloads) | sources | {sums})
        lines = (self.folder / sums).read_text().splitlines()
        self.assertEqual(lines, [f"{manifest[n]}  {n}" for n in sorted(manifest) if n != sums])
        for filename, digest in manifest.items():
            self.assertEqual(digest, stage._digest(self.folder / filename))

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

    def test_require_matching_draft_id_tag_and_exact_build_commit(self):
        with patch.object(stage.subprocess, "check_output") as lookup:
            for change in (
                {"id": 43},
                {"draft": False},
                {"prerelease": True},
                {"tag_name": "v1.0.0"},
                {"target_commitish": "main"},
                {"target_commitish": self.sha[:7]},
                {"target_commitish": "b" * 40},
                {"target_commitish": None},
            ):
                with self.subTest(change=change), patch.dict(self.draft, change):
                    with self.assertRaisesRegex(ValueError, "exact build SHA"):
                        stage._draft(self.repo, 42, self.tag, self.sha)
            lookup.assert_not_called()

    def test_conflicting_drafts_and_public_releases_stop_staging_on_any_page(self):
        self.pages = [
            [self.draft, *({"tag_name": "old", "id": i} for i in range(100, 199))],
            [],
        ]
        with patch.object(stage.subprocess, "check_output") as lookup:
            for draft in (False, True):
                self.pages[1] = [self.draft | {"id": 43, "draft": draft}]
                with self.assertRaisesRegex(ValueError, "same tag"):
                    stage._draft(self.repo, 42, self.tag, self.sha)
            lookup.assert_not_called()

    def test_unpublished_tag_and_matching_lightweight_or_annotated_tag(self):
        with patch.object(stage.subprocess, "check_output", return_value=json.dumps(self.view)):
            self.refs = [{"ref": "refs/tags/" + self.tag + "-preview"}]
            self.assertEqual(stage._draft(self.repo, 42, self.tag, self.sha), self.draft)
            for kind, sha in (("commit", self.sha), ("tag", "a" * 40)):
                self.refs = [{"ref": "refs/tags/" + self.tag, "object": {"type": kind, "sha": sha}}]
                self.assertEqual(stage._draft(self.repo, 42, self.tag, self.sha), self.draft)
            self.refs[0]["object"] = {"type": "commit", "sha": "c" * 40}
            with self.assertRaisesRegex(ValueError, "existing Git tag"):
                stage._draft(self.repo, 42, self.tag, self.sha)

    def test_cli_must_resolve_the_same_pinned_draft(self):
        for change in (
            {"apiUrl": self.draft["url"] + "0"},
            {"isDraft": False},
            {"isPrerelease": True},
            {"tagName": "v0.2.0"},
            {"targetCommitish": "main"},
        ):
            with (
                self.subTest(change=change),
                patch.object(
                    stage.subprocess, "check_output", return_value=json.dumps(self.view | change)
                ),
                self.assertRaisesRegex(ValueError, "did not resolve"),
            ):
                stage._draft(self.repo, 42, self.tag, self.sha)

    def test_never_overwrite(self):
        digest = hashlib.sha256(b"payload").hexdigest()
        want = {"file": digest, "second": "a" * 64}
        self.draft["assets"] = [{"name": "file", "digest": "sha256:" + digest, "state": "uploaded"}]
        self.assertEqual(stage._pending(self.draft, want), ["second"])
        with self.assertRaises(ValueError):
            stage._pending(self.draft | {"assets": [{"name": "other"}]}, want)
        self.draft["assets"][0]["digest"] = "sha256:" + "b" * 64
        with self.assertRaises(ValueError):
            stage._pending(self.draft, want)

    def test_local_execution_never_contacts_github(self):
        with patch.dict(os.environ, clear=True), self.assertRaises(ValueError):
            stage.main()
        self.api.assert_not_called()

    def test_attest_all_files_including_the_checksum_list(self):
        path = self.folder / "subjects"
        manifest = {"Aether-Full-source.zip": "b" * 64, "Aether-1-SHA256SUMS.txt": "a" * 64}
        stage._subjects(path, manifest)
        expected = (
            "a" * 64 + "  Aether-1-SHA256SUMS.txt\n" + "b" * 64 + "  Aether-Full-source.zip\n"
        )
        self.assertEqual(path.read_bytes(), expected.encode("ascii"))
        with self.assertRaises(FileExistsError):
            stage._subjects(path, manifest)

    def test_attest_only_complete_subjects(self):
        path = self.folder / "subjects"
        for data in ({}, {"Aether-app": "b" * 63}, {"Aether-app\nother": "a" * 64}):
            with self.assertRaises(ValueError):
                stage._subjects(path, data)
            self.assertFalse(path.exists())

    def test_upload_only_after_validation_and_verify_again_on_retry(self):
        path = self.folder / "subjects"
        env = {
            "GITHUB_ACTIONS": "true",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_REPOSITORY": self.repo,
            "GITHUB_SHA": self.sha,
            "RELEASE_ID": "42",
            "AETHER_SUBJECTS": str(path),
            "BUILD_RUNS": "123",
        }
        name = "Aether-Base-0.3.0-Windows-x64-Setup.exe"
        digest = "d" * 64

        def lookup(command, **kwargs):
            if command == ["git", "rev-parse", "HEAD"]:
                return self.sha
            self.assertEqual(command[:6], ["gh", "release", "view", self.tag, "-R", self.repo])
            return json.dumps(self.view)

        def upload(command, *, check):
            self.assertTrue(check)
            self.assertEqual(command[:4], ["gh", "release", "upload", self.tag])
            self.assertEqual(Path(command[4]).name, name)
            self.assertEqual(command[5:], ["-R", self.repo])
            self.draft["assets"].append(
                {"name": name, "state": "uploaded", "digest": "sha256:" + digest}
            )

        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(stage, "RELEASE_CANDIDATE", None),
            patch.object(stage, "__version__", "0.3.0"),
            patch.object(stage.tomllib, "loads", return_value={"project": {"version": "0.3.0"}}),
            patch.object(stage, "_collect", return_value={name: digest}),
            patch.object(stage.subprocess, "check_output", side_effect=lookup),
            patch.object(stage.subprocess, "run", side_effect=upload) as send,
        ):
            with patch.dict(self.view, isDraft=False), self.assertRaises(ValueError):
                stage.main()
            send.assert_not_called()
            self.assertFalse(path.exists())
            stage.main()
            self.assertEqual(path.read_text(), f"{digest}  {name}\n")
            path.unlink()  # A new hosted runner has its own temporary folder.
            stage.main()
            send.assert_called_once()
            self.assertEqual(path.read_text(), f"{digest}  {name}\n")
