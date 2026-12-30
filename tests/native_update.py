"""Update an installed RC1 to this build with the app's own updater, on GitHub runners.

A throwaway key signs a fixture release that lives only in this process. Shipped
builds trust none of it: the key, source and target are constructor arguments
with no setting, environment variable or command-line option behind them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from email.message import Message
from pathlib import Path
from unittest import mock

import psutil
from nacl.signing import SigningKey

from aether import RELEASE_VERSION, __version__, updater
from aether.update_manifest import UpdateError, manifest_name, package_names, seal
from aether.updater import Target, Updater
from scripts.desktop_build import PLATFORMS, ROOT, validate
from scripts.installers import _match, _run
from tests import native_keys, native_upgrade

OLD = "1.0.0-rc.1"
PORTABLE = {
    "Base": "6e3c5fef8453910a5924ffbaadae54da407058dd18f3f04e4a7481e0725783ff",
    "Full": "7fd523f0eb385840029f34504735d96a7503b9a399b755adafe9dd4139c53759",
}


class Reply:
    def __init__(self, stream, start=0, size=0, damage=b""):
        self.damage = damage
        self.stream, self.headers, self.status = stream, Message(), 206 if start else 200
        stream.seek(start)
        if start:
            self.headers["Content-Range"] = f"bytes {start}-{size - 1}/{size}"

    def read(self, count=-1):
        block = self.stream.read(count)
        if self.damage and block:
            block, self.damage = self.damage + block[1:], b""
        return block

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.stream.close()


class Release:
    """One signed fixture release containing the package built by this run."""

    def __init__(self, work, edition, kind, package):
        self.key = SigningKey.generate()
        self.package = package
        self.name = package_names(edition, RELEASE_VERSION, kind)[0]
        with package.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        row = {"name": self.name, "size": package.stat().st_size, "sha256": digest}
        payload = json.dumps({"format": 1, "version": RELEASE_VERSION, "files": [row]}).encode()
        self.envelope = work / "envelope.json"
        self.envelope.write_bytes(seal(payload, lambda data: self.key.sign(data).signature))
        self.listing = work / "listing.json"
        self.listing.write_text(
            json.dumps(
                [
                    {
                        "tag_name": "v" + RELEASE_VERSION,
                        "draft": False,
                        "prerelease": "-rc." in RELEASE_VERSION,
                        "assets": [{"name": manifest_name(RELEASE_VERSION)}],
                    }
                ]
            )
        )
        self.corrupt = False
        self.offsets = []

    def __call__(self, url, offset=0, cancelled=None):
        name = url.rpartition("/")[2]
        if name.startswith("releases?"):
            return Reply(self.listing.open("rb"))
        if name == manifest_name(RELEASE_VERSION):
            return Reply(self.envelope.open("rb"))
        assert name == self.name, url
        self.offsets.append(offset)
        # The wrong bytes with the right length must still be refused.
        damage = b"\0" if self.corrupt else b""
        return Reply(self.package.open("rb"), offset, self.package.stat().st_size, damage)


def _update(work, edition, kind, root, package):
    """Check, survive a stop and a corrupt transfer, then prepare the install."""
    release = Release(work, edition, kind, package)
    item = Updater(
        work / "data",
        keys=(release.key.verify_key.encode().hex(),),
        opener=release,
        target=Target(kind, root),
        version=OLD,
    )
    quiet = lambda *args: None  # noqa: E731
    assert item.check(quiet, lambda: False)["available"]
    selected = item.package(RELEASE_VERSION)
    calls = iter([False] * 5)
    try:
        item.download(selected, quiet, lambda: next(calls, True))
    except RuntimeError:
        pass
    saved = item.state()["found"]["received"]
    assert 0 < saved < selected["size"], saved
    item.download(selected, quiet, lambda: False)
    assert release.offsets == [0, saved], release.offsets
    # A second workspace starts from nothing and receives other bytes.
    release.corrupt = True
    other = Updater(
        work / "corrupt", keys=item.keys, opener=release, target=item.target, version=OLD
    )
    other.check(quiet, lambda: False)
    try:
        other.download(selected, quiet, lambda: False)
    except UpdateError as error:
        assert "does not match the signed release" in str(error), error
    assert not other.state()["found"]["ready"]
    print(f"Resumed a stopped download at {saved} bytes and refused a corrupt one.", flush=True)
    return item, item.prepare(selected, quiet, lambda: False)


def _running(program, seconds):
    """Wait for the relaunched desktop, then confirm that it stays up."""
    wanted = os.path.normcase(os.path.realpath(program))
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        for process in psutil.process_iter(["exe"]):
            path = process.info["exe"]
            if path and os.path.normcase(os.path.realpath(path)) == wanted:
                time.sleep(8)
                if not process.is_running():
                    raise ValueError("The updated desktop closed right after it opened.")
                return process
        time.sleep(0.5)
    raise ValueError("The updated desktop did not open.")


def _stop(process):
    everything = [*process.children(recursive=True), process]
    for item in everything:
        try:
            item.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(everything, timeout=30)


def _windows(work, edition, source, package, repo):
    old = native_upgrade._previous(work, repo, OLD, edition)
    target = work / ("Aether " + edition)
    silent = ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
    _run(old, *silent, "/SP-", "/NOICONS", "/CURRENTUSER", f"/DIR={target}")
    program = target / "Aether/Aether.exe"
    assert updater.detect(executable=program, frozen=True) == Target("windows", target.resolve())
    before = program.read_bytes()
    # Stands in for the old desktop while it saves and closes.
    closing = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    try:
        with (
            mock.patch.object(updater.os, "getpid", return_value=closing.pid),
            mock.patch.object(updater, "_other_copies", return_value=0),
            mock.patch.object(sys, "argv", ["aether"]),
        ):
            item, result = _update(work, edition, "windows", target, package)
        assert result["quit"]
        item.commit()
        updater.finish()
        time.sleep(12)
        if program.read_bytes() != before:
            raise ValueError("Setup replaced files before the old desktop closed.")
    finally:
        closing.kill()
        closing.wait()
    process = _running(program, 300)
    try:
        log = item.folder / "setup.log"
        print(log.read_text("utf-8", errors="replace")[-3000:], flush=True)
    finally:
        _stop(process)
    _match(source, target, allow_uninstaller=True)
    validate(target, edition)
    _run(target / "unins000.exe", *silent)


def _macos(work, edition, source, package, repo):
    with mock.patch.object(updater, "_other_copies", return_value=0):
        item, result = _update(work, edition, "macos", None, package)
    assert result["quit"]
    image = item.folder / item.found.package["name"]
    mark = subprocess.check_output(
        ["/usr/bin/xattr", "-p", "com.apple.quarantine", image], text=True
    )
    assert "Aether" in mark, mark
    item.commit()
    updater.finish()
    name = "Aether " + edition
    app = Path("/Volumes") / name / (name + ".app")
    deadline = time.monotonic() + 180
    while not app.exists() and time.monotonic() < deadline:
        time.sleep(1)
    if not app.exists():
        raise ValueError("macOS did not open the verified disk image.")
    try:
        _match(source / "Aether.app", app)
    finally:
        _run("/usr/bin/hdiutil", "detach", "-force", app.parent)
    print("Opened the verified image. Replacing the app stays a manual step.", flush=True)


def _portable(work, edition, source, package, repo):
    with (
        mock.patch.dict(native_upgrade.SUFFIX, linux="Linux-x86_64.tar.xz"),
        mock.patch.dict(native_upgrade.PREVIOUS[OLD][edition], linux=PORTABLE[edition]),
    ):
        old = native_upgrade._previous(work, repo, OLD, edition)
    apps = work / "apps"
    with tarfile.open(old, "r:xz") as archive:
        archive.extractall(apps, filter="data")
    (running,) = apps.iterdir()
    found = updater.detect(executable=running / "Aether/Aether", frozen=True)
    assert found == Target("portable", running.resolve()), found
    copy = work / "before"
    shutil.copytree(running, copy, symlinks=True)
    with mock.patch.object(sys, "argv", ["aether"]):
        item, result = _update(work, edition, "portable", running, package)
    fresh = apps / result["folder"]
    _match(source, fresh)
    _match(copy, running)
    with mock.patch.dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"):
        item.commit()
        updater.finish()
    _stop(_running(fresh / "Aether/Aether", 60))


def _debian(work, edition, source, package, repo):
    old = native_upgrade._previous(work, repo, OLD, edition)
    name = "aether-" + edition.lower()
    install = ("sudo", "apt-get", "install", "--yes", "--no-install-recommends")
    _run(*install, old)
    installed = Path("/opt") / name
    found = updater.detect(executable=installed / "Aether/Aether", frozen=True)
    assert found == Target("deb", installed), found
    _, result = _update(work, edition, "deb", installed, package)
    assert not result["quit"]
    command = shlex.split(result["command"])
    assert command[:3] == ["sudo", "apt", "install"], command
    _run(*command, "--yes")
    _match(source, installed)
    _run("sudo", "apt-get", "remove", "--yes", name)


def main(edition):
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("BUILD_RUNNER") != "github-hosted"
        or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
    ):
        raise RuntimeError("Use the manual desktop workflow on a disposable GitHub-hosted runner.")
    target = PLATFORMS[platform.system(), platform.machine().lower()]
    source = ROOT / "dist" / f"Aether-{edition}-{__version__}-{target}"
    steps = {
        "win32": [(_windows, "-Setup.exe")],
        "darwin": [(_macos, ".dmg")],
        "linux": [(_portable, ".tar.xz"), (_debian, ".deb")],
    }[sys.platform]
    with mock.patch.object(updater, "EDITION", edition):
        for step, suffix in steps:
            package = ROOT / "dist/packages" / (source.name + suffix)
            # macOS links /var, and downloads refuse linked parents.
            with tempfile.TemporaryDirectory(
                prefix="aether-update-", ignore_cleanup_errors=True
            ) as folder:
                with native_keys.kept() as check:
                    step(Path(folder).resolve(), edition, source, package, repo)
                    check(f"the {edition} update through {step.__name__[1:]}")
            print(f"Verified the {edition} update through {step.__name__[1:]}.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition", choices=("Base", "Full"), required=True)
    main(parser.parse_args().edition)
