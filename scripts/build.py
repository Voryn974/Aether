"""Build a private desktop distribution for the current system. Never publishes."""

from __future__ import annotations

import argparse
import filecmp
import hashlib
import http.client
import importlib.metadata
import platform
import plistlib
import re
import shutil
import socket
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
import venv
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OCR = (ROOT / "requirements-ocr.txt").is_file()
CHAT = "https://github.com/ggml-org/llama.cpp/releases/download/b13743/"
IMAGE = "https://github.com/leejet/stable-diffusion.cpp/releases/download/master-1352-400a530/"
# Digests from the named upstream releases. Never follow a floating latest tag.
# A separate Vulkan binary keeps CPU generation independent of GPU drivers.
# The Apple silicon image build has both CPU and Metal support.
GPU_ARCHIVES = {
    ("Linux", "x86_64"): (
        "sd-master-400a530-bin-Linux-Ubuntu-24.04-x86_64-vulkan.zip",
        "62a5d3f3913ec80cda499c2d2bd52e6d2e49eff6aa021dfbb2a5aa2bb8193d61",
    ),
    ("Windows", "amd64"): (
        "sd-master-400a530-bin-win-vulkan-x64.zip",
        "8deed846e8ca3d3aff009f64bbde37b23719b9484e8fd091382640bfecce694a",
    ),
}
ARCHIVES = {
    ("Linux", "x86_64"): (
        (
            "llama-b13743-bin-ubuntu-x64.tar.gz",
            "910db3430bca5f117d9e559f05e361923911def07921426b2fb33f7c6d02b568",
        ),
        (
            "sd-master-400a530-bin-Linux-Ubuntu-24.04-x86_64.zip",
            "d4ea6a1a1e3d98ae55efb136ea62c1e86406547896766fc14dd75cc75e9393dd",
        ),
    ),
    ("Windows", "amd64"): (
        (
            "llama-b13743-bin-win-cpu-x64.zip",
            "d354478ffd7e390a97d56469e6d039cb6a3f83fee4152f612cd6c8afb0f153cb",
        ),
        (
            "sd-master-400a530-bin-win-cpu-x64.zip",
            "3e33a8c40f7527dcf2a9e0942f44df200529badc1ba7e747c3bc023dcd7e4be0",
        ),
    ),
    ("Darwin", "arm64"): (
        (
            "llama-b13743-bin-macos-arm64.tar.gz",
            "fb427cec41ab9f33b0be11c321cf532b4e469b486a2db37fcaff3ae5c09f313d",
        ),
        (
            "sd-master-400a530-bin-Darwin-macOS-26.7.3-arm64.zip",
            "102e391f5a3cebfba1c31aa78d00bf3f26a6f5fcb013e5100797234af396a904",
        ),
    ),
}


def _universal_mac():
    return platform.system() == "Darwin" and platform.machine().lower() == "x86_64"


def _temporary_download_error(error):
    if isinstance(error, urllib.error.HTTPError):
        return error.code in (408, 429, 500, 502, 503, 504)
    if isinstance(error, urllib.error.URLError):
        error = error.reason
    return isinstance(
        error, (socket.gaierror, TimeoutError, ConnectionError, http.client.IncompleteRead)
    )


def _fetch_engine(url):
    """Retry short-lived network failures before verifying and caching the archive."""
    if not url.startswith("https://"):
        raise ValueError("Expected a secure runtime download.")
    delays = (2, 5)
    for attempt in range(len(delays) + 1):
        try:
            with urllib.request.urlopen(url, timeout=90) as source:
                if not source.geturl().startswith("https://"):
                    raise ValueError("Expected a secure runtime download.")
                limit = 65 * 1024**2
                data = source.read(limit)
                # HTTPResponse.read(limit) can return early at EOF even when
                # the server promised more bytes in Content-Length.
                remaining = getattr(source, "length", None)
                if len(data) < limit and remaining:
                    raise http.client.IncompleteRead(data, remaining)
                return data
        except (OSError, http.client.IncompleteRead) as error:
            if isinstance(error, urllib.error.HTTPError):
                error.close()
            if attempt == len(delays) or not _temporary_download_error(error):
                raise
            print(
                f"Runtime download interrupted. Retrying in {delays[attempt]} seconds.", flush=True
            )
            time.sleep(delays[attempt])


def _archive(folder, url, digest, download):
    path = folder / url.split("/")[-1]
    if not path.exists() and download:
        data = _fetch_engine(url)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected download for {path.name}")
        with path.open("xb") as dest:
            dest.write(data)
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != digest:
            raise ValueError(f"Runtime checksum mismatch: {path.name}")
    return path


def _unpack(archive: Path, folder: Path, program: str):
    """Only install required executable, shared libraries and notices."""
    folder.mkdir()

    def save(filename, stream):
        name = filename.rsplit("/", 1)[-1]
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", name):
            return
        binary = name in (program, program + ".exe")
        library = name.endswith((".dll", ".dylib", ".so")) or ".so." in name
        if "ggml-rpc" in name or ("-impl." in name and "server-impl." not in name):
            return
        if binary or library or name.startswith("LICENSE") or name.endswith(".txt"):
            with (folder / name).open("xb") as out:
                shutil.copyfileobj(stream, out)
            if binary or library:
                (folder / name).chmod(0o755)

    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            for entry in z.infolist():
                if not entry.is_dir():
                    with z.open(entry) as stream:
                        save(entry.filename, stream)
    else:
        with tarfile.open(archive) as tar:
            for entry in tar:
                if entry.isfile() or entry.issym():
                    with tar.extractfile(entry) as stream:
                        save(entry.name, stream)
    if not any((folder / n).is_file() for n in (program, program + ".exe")):
        raise ValueError(f"Missing {program}")


# Explicitly select published pages and figures. A developer may also have
# personal notes, unreviewed screenshots or exported records beside them.
_GUIDES = """
agents appearance attestations build cloud-models committee-budget committee generation
image-edits inbox-connections inbox-whatsapp inbox insights install instructions isolation
journal label-parsing linked-actions market-data market meals models nutrition planner
privacy profiles project-transfer projects quick render-devices roadmap studio training uninstall updates usage vault verification
voice workouts
""".split()
_FIGURES = """
agent-activity agent-project agents-map assistant committee-review custom-instructions full-today
full-meal-review full-today-layout image-comparison library local-render market-research
obsidian-graph privacy project-chats review-link stacked-chat studio-controls studio tips training
""".split()


def _copy_guides(source: Path, destination: Path) -> None:
    for folder, names, extension in (("", _GUIDES, ".md"), ("screenshots", _FIGURES, ".png")):
        directory = source / folder
        if directory.is_symlink() or (
            hasattr(directory, "is_junction") and directory.is_junction()
        ):
            raise ValueError("Use a regular documentation directory.")
        for name in names:
            page = directory / (name + extension)
            if page.is_symlink():
                raise ValueError(f"Use a regular documentation file for {page.name}.")
            if page.is_file():  # Base omits the guides for Full's planner.
                target = destination / folder / page.name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(page, target)


def _check_modules(program: Path):
    """Inspect compressed Python code as well as the loose files in a release."""
    from PyInstaller.archive.readers import CArchiveReader

    archive = CArchiveReader(str(program))
    code = archive.open_embedded_archive("PYZ.pyz")
    for module in (*archive.toc, *code.toc):
        parts = re.split(r"[./\\]", module.lower())
        if any(
            part in ("tests", "test", "__tests__", "fixtures")
            or part.startswith("test_")
            or part.endswith(("_test", "_smoke"))
            for part in parts
        ):
            raise ValueError(f"Unexpected test module in {program.name}: {module}")
    print(f"Verified {len(code.toc)} bundled Python modules in {program.name}.", flush=True)


def _notices(release: Path, inside: Path):
    """Keep upstream inventories and matching Debian library notices with the desktop."""
    folder = release / "notices"
    shutil.copytree(ROOT / "notices", folder)
    for component in ("pyside6-essentials", "pyside6-addons", "pyside6-webengine", "shiboken6"):
        for item in importlib.metadata.files(component) or []:
            if item.name.endswith(".cdx.json") and item.parent.name == "sboms":
                shutil.copyfile(item.locate(), folder / item.name)
    query = Path("/usr/bin/dpkg-query")
    arch = sysconfig.get_config_var("MULTIARCH")
    if sys.platform != "linux" or not arch or not query.is_file():
        return
    original = Path("/usr/lib") / arch
    paths = []
    for library in inside.glob("lib*"):
        if library.is_symlink() or not library.is_file():
            continue
        source = original / library.name
        if source.is_file() and filecmp.cmp(source, library, shallow=False):
            paths.append(str(source.resolve()))
    if not paths:
        return
    result = subprocess.run(
        [str(query), "-S", *sorted(set(paths))], capture_output=True, text=True, check=False
    )
    names = {line.partition(":")[0] for line in result.stdout.splitlines()}
    debian = folder / "debian"
    debian.mkdir()
    packages = []
    for name in sorted(names):
        if not re.fullmatch("[a-z0-9][a-z0-9+.-]*", name):
            continue
        source = Path("/usr/share/doc") / name / "copyright"
        if source.is_file():
            shutil.copyfile(source, debian / (name + ".txt"))
            packages.append(name)
    if packages:
        versions = subprocess.run(
            [str(query), "-W", "-f=${Package} ${source:Package} ${source:Version}\\n", *packages],
            capture_output=True,
            text=True,
            check=False,
        )
        (debian / "packages.txt").write_text(
            "Binary package / Source package / Source version\n" + versions.stdout, encoding="utf-8"
        )
        for name in ("GPL-2", "LGPL-2", "LGPL-2.1", "Apache-2.0", "BSD", "MPL-2.0"):
            license_file = Path("/usr/share/common-licenses") / name
            if license_file.is_file():
                shutil.copyfile(license_file, folder / (name + ".txt"))


def _check_ocr_target():
    """Fail before fetching dependencies when a pinned wheel cannot be used."""
    if not OCR or platform.system() != "Darwin":
        return
    major = platform.mac_ver()[0].split(".")[0]
    if major.isdecimal() and int(major) < 15:
        raise SystemExit(
            "The Full build needs macOS 15 or later for the pinned OCR wheel. "
            "On macOS 14, build Base or run Full from source without OCR. See docs/build.md."
        )


def bootstrap(args):
    """Use an ephemeral build environment so the desktop never needs a system pip install."""
    if args.output.exists():
        raise SystemExit("Choose a fresh --output directory. Existing builds are preserved.")
    _check_ocr_target()
    if sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32:
        raise SystemExit("Use 64-bit Python 3.12 for the one-command build.")
    if _universal_mac():
        from scripts import universal_macos

        universal_macos.check_interpreter(Path(sys.executable))
    elif not args.ui_only and (platform.system(), platform.machine().lower()) not in ARCHIVES:
        raise SystemExit("No pinned runtime for this architecture. Try --ui-only.")
    if args.wheels and not args.wheels.is_dir():
        raise SystemExit("The offline wheel folder does not exist.")
    with tempfile.TemporaryDirectory(prefix="aether-build-") as tmp:
        print("Preparing a temporary build environment…", flush=True)
        venv.EnvBuilder(with_pip=True).create(tmp)
        python = Path(tmp) / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        pip = [
            str(python),
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "install",
            "--only-binary=:all:",
            "--require-hashes",
            "--timeout",
            "90",
            "-r",
            str(ROOT / "build-requirements.txt"),
        ]
        if OCR:
            pip.extend(["-r", str(ROOT / "requirements-ocr.txt")])
        if args.wheels:
            pip.extend(["--no-index", "--find-links", str(args.wheels.absolute())])
        subprocess.run(pip, check=True, cwd=ROOT)
        if _universal_mac():
            environment = Path(tmp)
            wheel_dir = args.wheels.absolute() if args.wheels else environment
            for package, (url, digest) in universal_macos.ARM_WHEELS.items():
                if package == "tesserocr" and not OCR:
                    continue
                wheel = _archive(wheel_dir, url, digest, not args.wheels)
                universal_macos.merge_wheel(environment, package, wheel)
        cmd = [
            str(python),
            "-I",
            str(Path(__file__).resolve()),
            "--output",
            str(args.output.absolute()),
        ]
        if args.archives:
            cmd.extend(["--archives", str(args.archives.absolute())])
        else:
            cmd.append("--ui-only" if args.ui_only else "--fetch-engines")
        subprocess.run(cmd, check=True, cwd=ROOT)


def build(args):
    system = platform.system()
    # Both Mac packages include the same pinned Apple silicon engines. Intel
    # users can connect to external runtimes, including a local ComfyUI server.
    arch = "arm64" if _universal_mac() else platform.machine().lower()
    dist = args.output.absolute()
    if dist.exists():
        raise SystemExit("Choose a fresh --output directory. Existing builds are preserved.")
    _check_ocr_target()
    dist.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=dist.parent) as tmp:
        work = Path(tmp)
        cache = args.archives.absolute() if args.archives else work
        engines = []
        if not args.ui_only:
            if (system, arch) not in ARCHIVES:
                raise SystemExit("No pinned runtime for this architecture. Try --ui-only.")
            for (filename, digest), url in zip(ARCHIVES[system, arch], (CHAT, IMAGE), strict=True):
                engines.append(_archive(cache, url + filename, digest, args.fetch_engines))
            if (system, arch) in GPU_ARCHIVES:
                filename, digest = GPU_ARCHIVES[system, arch]
                engines.append(_archive(cache, IMAGE + filename, digest, args.fetch_engines))
        base = [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noupx",
            "--log-level",
            "WARN",
            "--distpath",
            str(work / "out"),
            "--workpath",
            str(work / "pyi"),
            "--specpath",
            str(work),
        ]
        cmd = [
            *base,
            # PyNaCl's compiled sodium extension loads this at runtime.
            # Static Python import discovery alone misses the dependency.
            "--hidden-import",
            "_cffi_backend",
            "--additional-hooks-dir",
            str(ROOT / "scripts" / "hooks"),
            "--name",
            "Aether",
            "--onedir",
            "--windowed",
            "--paths",
            str(ROOT),
            "--add-data",
            str(ROOT / "aether" / "ui") + ":aether/ui",
            "--add-data",
            str(ROOT / "notices") + ":notices",
            "--add-data",
            str(ROOT / "CHANGELOG.md") + ":.",
        ]
        if OCR:
            if importlib.metadata.version("tesserocr") != "2.13.0":
                raise SystemExit("Use the OCR version pinned in requirements-ocr.txt.")
            cmd.extend(
                [
                    "--collect-all",
                    "tesserocr",
                    "--add-data",
                    str(ROOT / "aether" / "tessdata") + ":aether/tessdata",
                ]
            )
        if system == "Windows":
            cmd.extend(["--icon", str(ROOT / "assets/aether.ico")])
        elif system == "Darwin":
            if _universal_mac():
                cmd.extend(["--target-architecture", "universal2"])
            # Qt ships its Darwin permission handlers separately from the
            # multimedia backend. Include the microphone handler where present.
            for file in importlib.metadata.files("pyside6-essentials") or []:
                if (
                    file.parent.name == "permissions"
                    and "microphone" in file.name.lower()
                    and file.suffix == ".dylib"
                ):
                    cmd.extend(["--add-binary", f"{file.locate()}:PySide6/Qt/plugins/permissions"])
            cmd.extend(
                [
                    "--icon",
                    str(ROOT / "assets/aether.icns"),
                    "--osx-bundle-identifier",
                    "local.aether.studio." + ("full" if OCR else "base"),
                ]
            )
        subprocess.run([*cmd, str(ROOT / "launch.py")], check=True, cwd=ROOT)
        release = work / "release"
        release.mkdir()
        name = "Aether.app" if system == "Darwin" else "Aether"
        application = release / name
        shutil.move(work / "out" / name, application)
        inside = application / ("Contents/Frameworks" if system == "Darwin" else "_internal")
        program = {"Darwin": "Contents/MacOS/Aether", "Windows": "Aether.exe"}.get(system, "Aether")
        _check_modules(application / program)
        # Drop unrelated input and QML tooling plugins from this fresh staging tree.
        if system == "Linux":
            for file in inside.rglob("*"):
                part = file.name.lower()
                if (
                    "virtualkeyboard" in part or "quick3d" in part or "qmltooling" in file.parts
                ) and (file.is_file() or file.is_symlink()):
                    file.unlink()
        if engines:
            _unpack(engines[0], inside / "runtime", "llama-server")
            _unpack(engines[1], inside / "diffusion", "sd-cli")
            if len(engines) == 3:
                _unpack(engines[2], inside / "diffusion-gpu", "sd-cli")
        if system == "Windows" and engines:
            subprocess.run(
                [
                    *base,
                    "--name",
                    "AetherSandbox",
                    "--paths",
                    str(ROOT),
                    "--onefile",
                    "--console",
                    str(ROOT / "scripts" / "windows_sandbox.py"),
                ],
                check=True,
                cwd=ROOT,
            )
            shutil.move(work / "out" / "AetherSandbox.exe", release)
            _check_modules(release / "AetherSandbox.exe")
        if system == "Linux":
            shutil.copyfile(ROOT / "assets/aether.png", release / "aether.png")
            isolated = release / "Aether-Isolated"
            isolated.write_text(
                '#!/bin/sh\nset -eu\ncd -P -- "$(dirname -- "$0")"\n'
                'exec ./Aether/Aether --isolated "$@"\n',
                encoding="utf-8",
            )
            isolated.chmod(0o755)
        for filename in ("README.md", "CHANGELOG.md", "SECURITY.md", "THIRD_PARTY.md"):
            if (ROOT / filename).is_file():
                shutil.copyfile(ROOT / filename, release / filename)
        _copy_guides(ROOT / "docs", release / "docs")
        # Keep the build guide's links usable in the Full desktop archive.
        for platform_name in ("android", "ios"):
            guide = Path("companions") / platform_name / "README.md"
            if (ROOT / guide).is_file():
                (release / guide).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / guide, release / guide)
        _notices(release, inside)
        if system == "Darwin":
            # Keep notices and the changelog in the app after a Finder drag install.
            resources = application / "Contents" / "Resources" / "Aether Documents"
            resources.mkdir()
            for filename in ("README.md", "CHANGELOG.md", "THIRD_PARTY.md", "SECURITY.md"):
                shutil.copyfile(release / filename, resources / filename)
            for folder in ("docs", "companions", "notices"):
                if (release / folder).is_dir():
                    shutil.copytree(release / folder, resources / folder)
            info = application / "Contents" / "Info.plist"
            values = plistlib.loads(info.read_bytes())
            version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"][
                "version"
            ]
            display_name = "Aether Full" if OCR else "Aether Base"
            values.update(
                CFBundleDisplayName=display_name,
                CFBundleName=display_name,
                CFBundleShortVersionString=version,
                CFBundleVersion=version,
                NSMicrophoneUsageDescription="Use the microphone for voice input you enable in Assistant. Speech is transcribed on this device.",
                LSMinimumSystemVersion="15.0" if OCR else "14.0",
            )
            info.write_bytes(plistlib.dumps(values))
            subprocess.run(
                ["/usr/bin/codesign", "--force", "--deep", "--sign", "-", str(application)],
                check=True,
            )

        release.rename(dist)
    print(f"Ready: {dist / name}")


if __name__ == "__main__":
    if _universal_mac():
        # Explicitly add the trusted export root when invoked with python -I.
        sys.path.insert(0, str(ROOT))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bootstrap",
        action="store_true",
        help="Build in a clean, temporary Python 3.12 environment with pinned wheels",
    )
    parser.add_argument(
        "--wheels", type=Path, help="With --bootstrap, only install Python wheels from this folder"
    )
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "Aether-desktop")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--fetch-engines",
        action="store_true",
        help="Download pinned, verified chat and image engines",
    )
    group.add_argument("--archives", type=Path, help="Offline folder of verified upstream archives")
    group.add_argument(
        "--ui-only", action="store_true", help="Use runtimes from PATH instead of bundling engines"
    )
    options = parser.parse_args()
    if options.wheels and not options.bootstrap:
        parser.error("--wheels requires --bootstrap.")
    try:
        if options.bootstrap:
            bootstrap(options)
        else:
            build(options)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Build failed: {exc}") from None
