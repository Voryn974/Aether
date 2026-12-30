"""Create native installers from a verified Aether desktop. No publishing."""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from pathlib import Path

from aether import RELEASE_CANDIDATE, RELEASE_VERSION
from scripts.desktop_build import PLATFORMS, ROOT, check_launch, validate


def _run(*command, timeout=600):
    print("Running", Path(command[0]).name, flush=True)
    subprocess.run([str(arg) for arg in command], check=True, timeout=timeout)


def _digest(file: Path) -> str:
    with file.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _match(source: Path, copy: Path, *, allow_uninstaller=False):
    """Compare bytes, owner execute permissions and link targets after extraction."""

    def inventory(root):
        result = {}
        for file in root.rglob("*"):
            relative = file.relative_to(root).as_posix()
            if file.is_symlink():
                result[relative] = ("link", str(file.readlink()))
            elif file.is_file():
                executable = os.name != "nt" and bool(file.stat().st_mode & 0o100)
                result[relative] = ("file", _digest(file), executable)
        return result

    original = inventory(source)
    unpacked = inventory(copy)
    if allow_uninstaller:
        for name in ("unins000.exe", "unins000.dat", "unins000.msg"):
            unpacked.pop(name, None)
    if not original or original != unpacked:
        changes = sorted(
            k for k in original.keys() | unpacked.keys() if original.get(k) != unpacked.get(k)
        )
        raise ValueError(f"Installed files differ from the inspected payload: {changes[:6]}")
    print(f"Matched {len(original)} files and links to their staged originals.", flush=True)


def _windows(root, output, edition, version, work, compiler, check_install):
    if not compiler or not compiler.is_file():
        raise ValueError("Use --iscc with the path to Inno Setup's ISCC.exe.")
    basename = root.name + "-Setup"
    installer = output / (basename + ".exe")
    if installer.exists():
        raise FileExistsError(installer)
    size = sum(f.stat().st_size for f in root.rglob("*") if f.is_file())
    _run(
        compiler,
        "/Qp",
        f"/DEdition={edition}",
        f"/DVersion={version}",
        f"/DDisplayVersion={RELEASE_VERSION}",
        f"/DFilename={basename}",
        f"/DPayload={root}",
        f"/DPayloadSize={size}",
        f"/DPayloadText={size / 1e9:.1f} GB",
        f"/DDestination={output}",
        ROOT / "scripts" / "windows.iss",
    )
    if not check_install:
        return
    # Only the disposable native Windows runner performs an install. A packaging
    # command on a developer PC must never change the existing installation.
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("BUILD_RUNNER") != "github-hosted"
    ):
        raise ValueError("Installation verification requires a disposable GitHub-hosted runner.")
    target = work / ("Aether " + edition)
    silent = ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
    setup = (installer, *silent, "/SP-", "/NOICONS", "/CURRENTUSER", f"/DIR={target}")
    _run(*setup)
    uninstall = target / "unins000.exe"
    if not uninstall.is_file():
        raise ValueError("Missing uninstaller.")

    def verify_copy():
        validate(target, edition)
        _match(root, target, allow_uninstaller=True)
        check_launch(target)

    try:
        verify_copy()
        # Repeat the same Setup over the installation. Only this disposable
        # runner verifies an in-place reinstall. A local build stops above.
        _run(*setup)
        verify_copy()
        print("Verified in-place Windows reinstall and second launch.", flush=True)
    finally:
        _run(uninstall, *silent)
    if (target / "Aether" / "Aether.exe").exists():
        raise ValueError("Uninstall did not remove the application.")
    print("Verified Windows install, startup and removal.", flush=True)


def _macos(root, output, edition, work):
    # A read-only image with a named .app so Base and Full may coexist.
    name = "Aether " + edition
    app = name + ".app"
    image = output / (root.name + ".dmg")
    folder = work / "volume"
    folder.mkdir()
    source = root / "Aether.app"
    _run("/usr/bin/ditto", source, folder / app)
    (folder / "Applications").symlink_to("/Applications")
    _run(
        "/usr/bin/hdiutil",
        "create",
        "-srcfolder",
        folder,
        "-volname",
        name,
        "-format",
        "UDZO",
        "-fs",
        "HFS+",
        image,
    )
    _run("/usr/bin/hdiutil", "verify", image)
    mount = work / "mounted"
    mount.mkdir()
    _run("/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, image)
    try:
        recovered = work / "installed"
        recovered.mkdir()
        _run("/usr/bin/ditto", mount / app, recovered / app)
        _match(source, recovered / app)
        check_launch(recovered, mac_name=app)
    finally:
        _run("/usr/bin/hdiutil", "detach", mount)
    print("Verified the application copied from the mounted disk image.", flush=True)


def _desktop_entry(edition: str) -> str:
    name = "aether-" + edition.lower()
    return f"""[Desktop Entry]
Type=Application
Name=Aether {edition}
Comment=Local AI assistant and creative studio
Exec=/opt/{name}/Aether/Aether
Icon={name}
Terminal=false
Categories=Utility;
StartupNotify=true
Actions=Offline;Uninstall;

[Desktop Action Offline]
Name=Start with external permissions locked
Exec=/opt/{name}/Aether/Aether --offline

[Desktop Action Uninstall]
Name=Uninstall…
Exec=/opt/{name}/Aether/Aether --uninstall
"""


def _check_linux_libraries(root: Path) -> None:
    """Check ELF dependencies without running the packaged programs or plugins."""
    env = dict(os.environ, LC_ALL="C")
    cache = subprocess.check_output(["/sbin/ldconfig", "-p"], text=True, env=env)
    host = {
        name
        for name, path in re.findall(r"^\s*(\S+) \([^)]*x86-64[^)]*\) => (.+)$", cache, re.M)
        if Path(path).is_file()
    }
    # Each engine starts independently. A library present only in the desktop
    # bundle must not hide a missing dependency in an engine or vice versa.
    engines = {"runtime", "diffusion", "diffusion-gpu"}
    provided = {group: set() for group in engines | {"desktop"}}
    required = {}
    for file in (root / "Aether").rglob("*"):
        if not file.is_file():
            continue
        with file.open("rb") as stream:
            if stream.read(4) != b"\x7fELF":
                continue
        group = file.parent.name if file.parent.name in engines else "desktop"
        provided[group].add(file.name)
        if file.is_symlink():
            continue
        info = subprocess.check_output(["/usr/bin/readelf", "-dW", file], text=True, env=env)
        for name in re.findall(r"\(NEEDED\).*?\[(.*?)\]", info):
            required.setdefault((group, name), file.relative_to(root))
    if not required:
        raise ValueError("No Linux runtime dependencies found in the desktop payload.")
    missing = [
        f"{name} required by {file}"
        for (group, name), file in required.items()
        if name not in provided[group] and name not in host
    ]
    if missing:
        raise ValueError("Missing Linux libraries: " + ", ".join(sorted(missing)))
    external = sorted({name for group, name in required if name not in provided[group]})
    print("Linux libraries supplied by this host:", ", ".join(external), flush=True)


def _debian_version(version):
    # Debian orders a tilde before the end of a string, so stable upgrades an RC.
    if RELEASE_CANDIDATE is None:
        return version
    return f"{version}~rc.{RELEASE_CANDIDATE}"


def _debian(root, output, edition, version, work):
    name = "aether-" + edition.lower()
    stage = work / "deb"
    payload = stage / "opt" / name
    shutil.copytree(root, payload, symlinks=True)
    for child in payload.rglob("*"):
        if not child.is_symlink():
            child.chmod(0o755 if child.is_dir() or child.stat().st_mode & 0o111 else 0o644)
    for folder in (
        "opt",
        "opt/" + name,
        "DEBIAN",
        "usr",
        "usr/bin",
        "usr/share",
        "usr/share/applications",
        "usr/share/pixmaps",
    ):
        directory = stage / folder
        directory.mkdir(exist_ok=True)
        directory.chmod(0o755)
    (stage / "usr" / "bin" / name).symlink_to(f"../../opt/{name}/Aether/Aether")
    icon = stage / "usr/share/pixmaps" / (name + ".png")
    shutil.copyfile(payload / "aether.png", icon)
    icon.chmod(0o644)
    desktop = stage / "usr/share/applications" / (name + ".desktop")
    desktop.write_text(_desktop_entry(edition), encoding="utf-8")
    desktop.chmod(0o644)
    size = sum(
        (f.stat().st_size + 1023) // 1024
        for f in stage.rglob("*")
        if not f.is_symlink() and f.is_file()
    )
    control = stage / "DEBIAN/control"
    control.write_text(
        f"Package: {name}\nVersion: {_debian_version(version)}\nArchitecture: amd64\n"
        "Maintainer: Aether contributors <maintainers@aether.invalid>\n"
        f"Section: utils\nPriority: optional\nInstalled-Size: {size}\n"
        "Depends: libc6 (>= 2.39), libstdc++6, libgcc-s1, libgl1, libegl1, libopengl0, "
        "libpulse0, libva2, libva-drm2, libdrm2, "
        "libwayland-client0, libwayland-cursor0, libwayland-egl1, "
        "libxcb1, libxcb-dri3-0, libssl3t64 | libssl3, "
        "libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, "
        "libxcb-render-util0, libxcb-shape0, libxcb-xkb1, libxcb-util1, libx11-xcb1, libxss1, "
        "libnss3, libdbus-1-3, libgomp1, libvulkan1\n"
        f"Description: Aether {edition} desktop assistant and creative studio\n"
        " Includes a standalone desktop runtime. Download model weights separately.\n",
        encoding="utf-8",
    )
    control.chmod(0o644)
    deb = output / (root.name + ".deb")
    _run("dpkg-deb", "--root-owner-group", "--threads-max=2", "-Zxz", "-z4", "--build", stage, deb)
    actual = subprocess.check_output(["dpkg-deb", "--field", deb, "Version"], text=True).strip()
    if actual != _debian_version(version):
        raise ValueError("The Debian package version does not match this release.")
    recovered = work / "installed"
    _run("dpkg-deb", "--extract", deb, recovered)
    if (recovered / "usr/bin" / name).resolve(
        strict=True
    ) != recovered / "opt" / name / "Aether/Aether":
        raise ValueError("Invalid launcher in .deb.")
    installed = recovered / "opt" / name
    _match(root, installed)
    validate(installed, edition)
    check_launch(installed)


def _portable(root, output, edition, work):
    # Non-Debian Linux users can extract the entire folder and run Aether directly.
    def clean(info):
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        return info

    package = output / (root.name + ".tar.xz")
    with tarfile.open(package, "x:xz", preset=4) as archive:
        archive.add(root, arcname=root.name, filter=clean)
    recovered = work / "portable"
    with tarfile.open(package, "r:xz") as archive:
        archive.extractall(recovered, filter="data")
    installed = recovered / root.name
    _match(root, installed)
    validate(installed, edition)
    check_launch(installed)


def _finish_packages(staging: Path, output: Path, basename: str):
    """Check the entire expected set before exposing any installer for download."""
    suffixes = {
        "win32": ("-Setup.exe",),
        "darwin": (".dmg",),
        "linux": (".deb", ".tar.xz"),
    }[sys.platform]
    expected = [staging / (basename + suffix) for suffix in suffixes]
    if set(staging.iterdir()) != set(expected):
        raise ValueError("Expected a complete set of native packages with no extra files.")
    hashes = {}
    for package in expected:
        if package.is_symlink() or not package.is_file() or not package.stat().st_size:
            raise ValueError(f"Expected a regular, nonempty installer: {package.name}")
        destination = output / package.name
        if os.path.lexists(destination):
            raise FileExistsError(destination)
        hashes[package] = _digest(package)
    for package, digest in hashes.items():
        package.rename(output / package.name)
        print(digest, package.name, sep="  ")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition", choices=("Base", "Full"), required=True)
    parser.add_argument("--input", default=ROOT / "dist", type=Path)
    parser.add_argument("--output", default=ROOT / "dist" / "packages", type=Path)
    parser.add_argument("--iscc", type=Path, help="Path to Inno Setup compiler on Windows")
    parser.add_argument(
        "--verify-windows-install",
        action="store_true",
        help="Run installer and uninstaller on a disposable GitHub runner",
    )
    args = parser.parse_args()
    target = PLATFORMS.get((platform.system(), platform.machine().lower()))
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    if not target or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        parser.error("Check the build target and version.")
    edition = args.edition
    root = args.input.resolve() / f"Aether-{edition}-{version}-{target}"
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if output.is_relative_to(root) or any(output.glob(root.name + "*")):
        parser.error("Choose a fresh --output folder outside the desktop tree.")
    validate(root, edition)
    # Build on the output filesystem so a verified package can move into place
    # without a second copy. A failed startup check leaves no named installer.
    with (
        tempfile.TemporaryDirectory(prefix="aether-package-") as tmp,
        tempfile.TemporaryDirectory(prefix=".aether-stage-", dir=output) as pending,
    ):
        work = Path(tmp)
        staging = Path(pending)
        if sys.platform == "win32":
            _windows(root, staging, edition, version, work, args.iscc, args.verify_windows_install)
        elif sys.platform == "darwin":
            _macos(root, staging, edition, work)
        else:
            _check_linux_libraries(root)
            _debian(root, staging, edition, version, work)
            _portable(root, staging, edition, work)
        _finish_packages(staging, output, root.name)


if __name__ == "__main__":
    main()
