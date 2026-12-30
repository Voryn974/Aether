"""Stage exact build artifacts on an existing draft. Publication is a separate decision.

Stable releases use main. A release candidate requires its own matching branch,
builds and prerelease draft. Verify GitHub's digest before opening an archive.
No downloaded code runs in the write-enabled job.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import tomllib
import zipfile
from pathlib import Path, PurePosixPath

from aether import RELEASE_CANDIDATE, __version__
from scripts import export

ROOT = Path(__file__).resolve().parents[1]
EDITIONS = ("Base", "Full")
SUFFIXES = {
    "windows-2025": ("Windows-x64-Setup.exe",),
    "ubuntu-24.04": ("Linux-x86_64.deb", "Linux-x86_64.tar.xz"),
    "macos-26": ("macOS-arm64.dmg",),
    "macos-15": ("macOS-arm64.dmg",),
    "macos-latest": ("macOS-arm64.dmg",),
    "macos-26-intel": ("macOS-universal2.dmg",),
    "macos-15-intel": ("macOS-universal2.dmg",),
}
MAX_ASSET = 1 << 30


def _api(path: str):
    data = subprocess.check_output(["gh", "api", "repos/{owner}/{repo}/" + path])
    return json.loads(data)


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _release_target(ref: str, version: str) -> tuple[str, str]:
    """Derive the allowed branch and tag from the checked-out release metadata."""
    if version != __version__ or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("The project and desktop must have the same numeric version.")
    if RELEASE_CANDIDATE is None:
        if ref != "refs/heads/main":
            raise ValueError("Only main can stage a stable release.")
        return "main", "v" + version
    if (
        ref != "refs/heads/release/1.0"
        or version != "1.0.0"
        or type(RELEASE_CANDIDATE) is not int
        or RELEASE_CANDIDATE < 1
    ):
        raise ValueError("Stage a numbered 1.0 candidate only from release/1.0.")
    return "release/1.0", f"v{version}-rc.{RELEASE_CANDIDATE}"


def _artifacts(runs: str, commit: str, repo: str, *, branch: str = "main"):
    if not re.fullmatch(r"[1-9]\d{0,18}(?:,[1-9]\d{0,18}){0,5}", runs, re.ASCII):
        raise ValueError("Provide one to six desktop build run IDs.")
    result = {}
    mac = set()
    for run in runs.split(","):
        build = _api(f"actions/runs/{run}")
        if (
            build["path"] != ".github/workflows/desktop.yml"
            or build["conclusion"] != "success"
            or build["event"] != "workflow_dispatch"
            or build["head_branch"] != branch
            or build["head_sha"] != commit
            or build["head_repository"]["full_name"] != repo
        ):
            raise ValueError("Require a successful desktop build of this exact branch and commit.")
        for item in _api(f"actions/runs/{run}/artifacts")["artifacts"]:
            name = item["name"]
            match = re.fullmatch(r"Aether-(Base|Full)-([a-z0-9.-]+)", name)
            if (
                not match
                or match[2] not in SUFFIXES
                or item["expired"]
                or type(item["id"]) is not int
                or not 1 <= item["size_in_bytes"] <= 2 * MAX_ASSET
                or not re.fullmatch("sha256:[0-9a-f]{64}", item["digest"])
            ):
                raise ValueError("Missing, expired or unexpected build artifact.")
            edition, platform = match.groups()
            key = edition, platform.split("-")[0]
            if key in result:
                raise ValueError("Specify only one build of each edition and platform.")
            if key[1] == "macos":
                mac.add(SUFFIXES[platform])
            result[key] = (item, platform)
    coverage = {(e, p) for e in EDITIONS for p in ("windows", "ubuntu", "macos")}
    if set(result) != coverage or len(mac) != 1:
        raise ValueError("Supply matching Base and Full builds for all three desktop systems.")
    return result


def _unpack(package: Path, destination: Path, expected: set[str], digest: str):
    if "sha256:" + _digest(package) != digest:
        raise ValueError("GitHub build archive checksum mismatch.")
    with zipfile.ZipFile(package) as archive:
        if sorted(archive.namelist()) != sorted(expected):
            raise ValueError("Build archive contains unexpected or missing files.")
        for entry in archive.infolist():
            if not 1 <= entry.file_size <= MAX_ASSET:
                raise ValueError("Unexpected installer size.")
            with archive.open(entry) as src, (destination / entry.filename).open("xb") as target:
                shutil.copyfileobj(src, target, 1 << 20)


def _collect(output: Path, version: str, artifacts: dict, commit: str, *, label: str):
    for (edition, _), (item, platform) in artifacts.items():
        names = {f"Aether-{edition}-{version}-{suffix}" for suffix in SUFFIXES[platform]}
        package = output / "build.zip"
        with package.open("xb") as temp:
            subprocess.run(
                ["gh", "api", "repos/{owner}/{repo}/actions/artifacts/" + str(item["id"]) + "/zip"],
                stdout=temp,
                check=True,
            )
        _unpack(package, output, names, item["digest"])
        package.unlink()
        print(f"Verified {item['name']}", flush=True)

    files = export.snapshot(commit)
    for edition in EDITIONS:
        export.export(files, output, edition)
    if label != version:
        # Native filenames are numeric. Distinguish RC downloads from stable
        # downloads without modifying any bytes verified in the build jobs.
        for path in list(output.iterdir()):
            path.rename(path.with_name(path.name.replace(f"-{version}-", f"-{label}-", 1)))
        (output / f"Aether-{label}-CHANGELOG.md").write_bytes(files[PurePosixPath("CHANGELOG.md")])
    manifest = {file.name: _digest(file) for file in sorted(output.iterdir())}
    checksums = output / f"Aether-{label}-SHA256SUMS.txt"
    checksums.write_text(
        "".join(f"{digest}  {name}\n" for name, digest in manifest.items()), encoding="ascii"
    )
    print(checksums.read_text("ascii"), flush=True)
    return {**manifest, checksums.name: _digest(checksums)}


def _check_git_tag(tag: str, commit: str):
    # A new draft normally has no Git ref until publication. An existing ref
    # takes precedence over target_commitish, even for a correctly pinned draft.
    for ref in _api(f"git/matching-refs/tags/{tag}"):
        if ref["ref"] != f"refs/tags/{tag}":
            continue
        obj = ref["object"]
        for _ in range(8):
            if obj["type"] != "tag":
                break
            if not re.fullmatch(r"[a-f0-9]{40}", obj["sha"]):
                raise ValueError("Unexpected annotated tag identifier.")
            obj = _api("git/tags/" + obj["sha"])["object"]
        if obj["type"] != "commit" or obj["sha"] != commit:
            raise ValueError("The existing Git tag does not point to the reviewed commit.")


def _draft(repo: str, release_id: int, tag: str, commit: str):
    release = _api(f"releases/{release_id}")
    prerelease = "-rc." in tag
    if (
        release["id"] != release_id
        or release["draft"] is not True
        or release.get("prerelease") is not prerelease
        or release["tag_name"] != tag
        or release.get("target_commitish") != commit
    ):
        raise ValueError("Require the specified unpublished draft pinned to the exact build SHA.")

    # The upload command selects by tag. Reject other drafts or published
    # releases with that tag even when the CLI happens to find our draft first.
    page = 1
    while True:
        releases = _api(f"releases?per_page=100&page={page}")
        if any(item["tag_name"] == tag and item["id"] != release_id for item in releases):
            raise ValueError("Another release uses the same tag. No assets will be overwritten.")
        if len(releases) < 100:
            break
        page += 1
    _check_git_tag(tag, commit)
    # The REST releases/tags endpoint only resolves published releases. Use
    # the same CLI lookup as 'gh release upload' to check a draft by tag.
    view = subprocess.check_output(
        [
            "gh",
            "release",
            "view",
            tag,
            "-R",
            repo,
            "--json",
            "apiUrl,isDraft,isPrerelease,tagName,targetCommitish",
        ]
    )
    if json.loads(view) != {
        "apiUrl": release["url"],
        "isDraft": True,
        "isPrerelease": prerelease,
        "tagName": tag,
        "targetCommitish": commit,
    }:
        raise ValueError("The release tag did not resolve to the specified pinned draft.")
    return release


def _pending(release, manifest):
    remaining = manifest.copy()
    for item in release["assets"]:
        name = item["name"]
        if (
            name not in remaining
            or item["state"] != "uploaded"
            or item["digest"] != "sha256:" + remaining.pop(name)
        ):
            raise ValueError("Unexpected draft asset. Nothing will be overwritten.")
    return list(remaining)


def _subjects(path: Path, manifest: dict[str, str]):
    """Only hand the action digests matched against the complete draft.

    The public checksum list cannot contain its own hash. Include that hash
    here so a user can also verify the checksum list directly with GitHub.
    """
    lines = []
    for name, digest in sorted(manifest.items()):
        if not re.fullmatch(r"Aether-[a-zA-Z0-9._-]+", name) or not re.fullmatch(
            "[0-9a-f]{64}", digest
        ):
            raise ValueError("Invalid attestation subject.")
        lines.append(f"{digest}  {name}\n")
    if not lines:
        raise ValueError("The release has no attestation subjects.")
    with path.open("x", encoding="ascii", newline="\n") as subjects:
        subjects.writelines(lines)


def main():
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
        or not os.environ.get("AETHER_SUBJECTS")
        or not re.fullmatch("[1-9][0-9]{0,18}", os.environ.get("RELEASE_ID", ""))
    ):
        raise ValueError("Run this command through the manual staging workflow.")
    repo, commit = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_SHA"]
    if subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() != commit:
        raise ValueError("The local checkout does not match this run.")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    branch, tag = _release_target(os.environ.get("GITHUB_REF", ""), version)
    release_id = int(os.environ["RELEASE_ID"])
    artifacts = _artifacts(os.environ["BUILD_RUNS"].replace(" ", ""), commit, repo, branch=branch)
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp)
        manifest = _collect(output, version, artifacts, commit, label=tag[1:])
        todo = _pending(_draft(repo, release_id, tag, commit), manifest)
        if todo:
            filenames = [str(output / name) for name in todo]
            subprocess.run(["gh", "release", "upload", tag, *filenames, "-R", repo], check=True)
        if _pending(_draft(repo, release_id, tag, commit), manifest):
            raise ValueError("The uploaded assets are incomplete.")
        _subjects(Path(os.environ["AETHER_SUBJECTS"]), manifest)
        print("Verified all assets on the unpublished release.", flush=True)


if __name__ == "__main__":
    main()
