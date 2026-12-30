"""Upgrade actual installer payloads on disposable GitHub runners, outside the source ZIPs."""

from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from aether import __version__
from scripts.desktop_build import PLATFORMS, ROOT, check_launch, validate
from scripts.installers import _debian_version, _digest, _match, _run
from tests import native_keys

# Frozen at the two published, attested releases. Never run an installer
# supplied by a moving branch, API response or dispatch argument.
PREVIOUS = {
    "0.7.0": {
        "Base": {
            "linux": "14306382ac31cfa4fdce56b29a96b241f283f0254151fcc6c5edaae2f3312254",
            "win32": "315a1ab6ea23da0ec9f098cade19c3b971dd48347a254c99df12de15852c129f",
            "darwin": "7cc3b2b05197a71efa3f2308150c063d8dc90c9e84d315b537b6f9cbd783db74",
        },
        "Full": {
            "linux": "72eb65479fb529dccbd9720d53e94b4057e3769b76f223bc1c261fbfa065c1b3",
            "win32": "5b3385e0688b529207e2563dc4c1c5ff8e68e61ec20a0eaccc43d19b11042d1b",
            "darwin": "c80ded702a1d35c696ffe4ef7a087cf3cca9465bd0a3d8904339dcde4702293c",
        },
    },
    "1.0.0-rc.1": {
        "Base": {
            "linux": "57e106f65d22f330ebb382534cbd184b1913fded263d74a17228ae2d97613429",
            "win32": "c238ef4ff15685b19fccacbbb3b45b93fec0d464b2a11a2add8bb0d6dde47e4b",
            "darwin": "ad11f7b49b64db254fb517de38619c31ce655e9d29d4b51ff2c49c7a382570b4",
        },
        "Full": {
            "linux": "8d4be34196b1113e6450062ab42be54fc17599698cb22e98f8b29271c739dd27",
            "win32": "5a8c805866062dbb57ae2ca6988673b46a801a246697b122917ad0d45217bc34",
            "darwin": "72a8d0c3226771e5dcbe588cbd722fc2bb6173739dd0d13188fa8867a791a281",
        },
    },
}
SUFFIX = {
    "linux": "Linux-x86_64.deb",
    "win32": "Windows-x64-Setup.exe",
    "darwin": "macOS-universal2.dmg",
}


def _previous(work, repo, version, edition):
    expected = PREVIOUS[version][edition][sys.platform]
    path = work / f"Aether-{edition}-{version}-{SUFFIX[sys.platform]}"
    _run(
        "curl",
        "--disable",
        "--fail",
        "--silent",
        "--location",
        "--proto",
        "=https",
        "--proto-redir",
        "=https",
        "--retry",
        "2",
        "--max-filesize",
        "650000000",
        "--max-time",
        "300",
        "--output",
        path,
        f"https://github.com/{repo}/releases/download/v{version}/{path.name}",
        timeout=940,
    )
    if _digest(path) != expected:
        raise ValueError(f"Published {version} installer differs from its reviewed digest.")
    print(f"Verified pinned {version} installer for {edition}.", flush=True)
    return path


def _windows(work, edition, source, packages):
    target = work / ("Aether " + edition)
    silent = ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
    uninstaller = target / "unins000.exe"

    def install(package):
        _run(package, *silent, "/SP-", "/NOICONS", "/CURRENTUSER", f"/DIR={target}")
        if not uninstaller.is_file():
            raise ValueError("Missing uninstaller after Setup.")
        validate(target, edition)
        check_launch(target)

    def remove():
        if uninstaller.is_file():
            _run(uninstaller, *silent)
            # The command returns while a temporary copy still removes files, and
            # deletes unins000.exe last. Wait, or the next Setup loses its own.
            deadline = time.monotonic() + 60
            while uninstaller.exists() and time.monotonic() < deadline:
                time.sleep(0.5)
            if uninstaller.exists():
                raise ValueError("The uninstaller did not finish.")
        if (target / "Aether" / "Aether.exe").exists():
            raise ValueError("Setup left the application behind.")

    try:
        for package in packages:
            install(package)
        _match(source, target, allow_uninstaller=True)
    finally:
        remove()
    try:
        install(packages[0])
    finally:
        remove()


def _macos(work, edition, source, packages):
    name = f"Aether {edition}.app"
    target = work / name
    mount = work / "mounted"
    mount.mkdir()
    for index, image in enumerate(packages):
        incoming = work / "incoming.app"
        _run("/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, image)
        try:
            _run("/usr/bin/ditto", mount / name, incoming)
        finally:
            _run("/usr/bin/hdiutil", "detach", mount)
        # Replace the entire bundle like a Finder copy. Keep the old copy
        # outside the destination so obsolete resources cannot be merged.
        if index:
            target.rename(work / f"previous-{index}.app")
        incoming.rename(target)
        check_launch(work, mac_name=name)
    _match(source / "Aether.app", target)
    target.rename(work / "candidate.app")
    (work / "previous-1.app").rename(target)
    check_launch(work, mac_name=name)


def _linux(work, edition, source, packages):
    # Use dpkg's own unpack, configure and removal paths without sudo. A
    # private status copy allows normal dependency checks without touching
    # the runner's package database or any of its installed applications.
    root = work / "debian-root"
    database = root / "var/lib/dpkg"
    info = database / "info"
    info.mkdir(parents=True)
    shutil.copyfile("/var/lib/dpkg/status", database / "status")
    # Copy the host's package inventories only. No maintainer scripts or
    # triggers belong in the rehearsal database.
    for inventory in Path("/var/lib/dpkg/info").glob("*.list"):
        shutil.copyfile(inventory, info / inventory.name)
    name = "aether-" + edition.lower()
    target = root / "opt" / name
    launcher = root / "usr/bin" / name
    command = (
        "dpkg",
        "--force-not-root",
        "--no-triggers",
        f"--root={root}",
        f"--log={work / 'dpkg.log'}",
    )

    def install(package, expected):
        _run(*command, "--install", package)
        query = ["dpkg-query", f"--admindir={database}", "-W", "-f=${Status} ${Version}", name]
        if subprocess.check_output(query, text=True) != f"install ok installed {expected}":
            raise ValueError("dpkg did not activate the expected version.")
        if launcher.resolve(strict=True) != target / "Aether/Aether":
            raise ValueError("The package launcher changed during upgrade.")
        validate(target, edition)
        check_launch(target)

    def remove():
        _run(*command, "--remove", name)
        if launcher.is_symlink() or (target / "Aether/Aether").exists():
            raise ValueError("dpkg left a desktop launcher or executable behind.")

    versions = ("0.7.0", "1.0.0~rc.1", _debian_version(__version__))
    for package, version in zip(packages, versions, strict=True):
        install(package, version)
    _match(source, target)
    remove()
    install(packages[0], versions[0])
    remove()


def main(edition):
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("BUILD_RUNNER") != "github-hosted"
        or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
        or not re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+", repo)
    ):
        raise RuntimeError("Use the manual desktop workflow on a disposable GitHub-hosted runner.")
    target = PLATFORMS[platform.system(), platform.machine().lower()]
    source = ROOT / "dist" / f"Aether-{edition}-{__version__}-{target}"
    suffix = {"linux": ".deb", "win32": "-Setup.exe", "darwin": ".dmg"}[sys.platform]
    candidate = ROOT / "dist/packages" / (source.name + suffix)
    if not candidate.is_file():
        raise ValueError("Build this edition before testing its upgrade.")
    verify = {"linux": _linux, "win32": _windows, "darwin": _macos}[sys.platform]
    with tempfile.TemporaryDirectory(prefix="aether-upgrade-") as folder:
        work = Path(folder)
        previous = [_previous(work, repo, version, edition) for version in PREVIOUS]
        with native_keys.kept() as check:
            verify(work, edition, source, [*previous, candidate])
            check(f"{edition} upgrades and removal")
    print(f"Verified {edition} upgrades from 0.7.0 through RC1 and return to 0.7.0.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition", choices=("Base", "Full"), required=True)
    main(parser.parse_args().edition)
