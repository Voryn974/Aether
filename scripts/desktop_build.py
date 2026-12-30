"""Build a single native desktop from a committed, edition-specific export."""

from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path, PurePosixPath

from scripts import export

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = {
    ("Linux", "x86_64"): "Linux-x86_64",
    ("Windows", "amd64"): "Windows-x64",
    ("Darwin", "arm64"): "macOS-arm64",
    ("Darwin", "x86_64"): "macOS-universal2",
}


def check_path(path: PurePosixPath) -> None:
    """Reject development files, personal settings and model weights."""
    if (
        export.development_only(path)
        or path.suffix.lower()
        in {
            ".aether",
            ".aetherproject",
            ".aetherhealth",
            ".gguf",
            ".safetensors",
            ".sqlite",
            ".sqlite3",
            ".key",
            ".log",
        }
        or path.name.lower().endswith((".sqlite3-wal", ".sqlite3-shm", ".sqlite3-journal"))
        or path.name.lower()
        in {
            "appearance.json",
            "instructions.json",
            "menu.json",
            "menu.lock",
            "paper-journal.json",
            "paper-journal.lock",
            "committees.json",
            "chat-history.json",
            "projects.json",
            "planner.json",
            "studio-presets.json",
            "options.json",
            "updates.json",
            "cloud-keys.json",
        }
        or any(part.startswith(".env") or part in {".git", ".aether"} for part in path.parts)
    ):
        raise ValueError(f"Unexpected file in package: {path}")


def validate(root: Path, edition: str) -> None:
    """Inspect the staged payload, including Python's compressed standard library."""
    full = edition == "Full"
    for path in root.rglob("*"):
        check_path(PurePosixPath(path.relative_to(root).as_posix()))
        if path.is_symlink():
            if path.readlink().is_absolute() or not path.resolve(strict=True).is_relative_to(root):
                raise ValueError(f"Unexpected external link: {path.name}")
        elif path.suffix == ".zip":
            with zipfile.ZipFile(path) as archive:
                for name in archive.namelist():
                    check_path(PurePosixPath(name))
    verify_profile_modules(root)
    ocr = "tesserocr*.pyd" if os.name == "nt" else "tesserocr*.so"
    for pattern in ("workouts.js", "meals.js", "eng.traineddata", ocr):
        if any(root.rglob(pattern)) != full:
            raise ValueError(f"Incorrect {edition} contents: {pattern}")
    for name in (
        "CHANGELOG.md",
        "README.md",
        "THIRD_PARTY.md",
        "SECURITY.md",
        "notices/Python.txt",
    ):
        if not (root / name).is_file():
            raise ValueError(f"Missing desktop file: {name}")


def verify_profile_modules(root: Path) -> None:
    """PyNaCl's two native modules are required even on Standard startup."""
    suffix = ".pyd" if os.name == "nt" else ".so"
    for name in ("_cffi_backend", "_sodium"):
        modules = root.rglob(name + "*" + suffix)
        if not any(p.is_file() and p.name.split(".")[0] == name for p in modules):
            raise ValueError(f"Missing native profile module: {name}")


def check_launch(root: Path, *, mac_name="Aether.app") -> None:
    """Launch this build with temporary local storage and external permissions locked."""
    ext = ".exe" if os.name == "nt" else ""
    if sys.platform == "darwin":
        from scripts.universal_macos import verify_application

        contents = root / mac_name / "Contents"
        app = contents / "MacOS" / "Aether"
        internal = contents / "Frameworks"
        subprocess.run(
            [
                "/usr/bin/codesign",
                "--verify",
                "--deep",
                "--strict",
                "--all-architectures",
                str(contents.parent),
            ],
            check=True,
        )
        verify_application(contents, universal=platform.machine().lower() == "x86_64")
    else:
        app = root / "Aether" / ("Aether" + ext)
        internal = app.parent / "_internal"
    with tempfile.TemporaryDirectory(prefix="aether-check-") as tmp:
        env = (
            dict(os.environ)
            if sys.platform == "darwin"
            else dict(os.environ, HOME=tmp, USERPROFILE=tmp)
        )
        if sys.platform == "linux":
            env.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
        engines = [("runtime", "llama-server"), ("diffusion", "sd-cli")]
        if sys.platform != "darwin":
            engines.append(("diffusion-gpu", "sd-cli"))
        for folder, name in engines:
            program = internal / folder / (name + ext)
            if not program.is_file():
                raise ValueError(f"Missing runtime: {program}")
            if sys.platform == "darwin" and platform.machine().lower() == "x86_64":
                print(f"Verified {name} for Apple silicon. Skipping its launch on Intel.")
                continue
            if (
                folder == "diffusion"
                and sys.platform == "darwin"
                and int(platform.mac_ver()[0].split(".")[0]) < 26
            ):
                print("Bundled image runtime needs macOS 26. Skipping its launch on this Mac.")
                continue
            if folder == "diffusion-gpu" and os.name == "nt":
                loader = Path(os.environ["SYSTEMROOT"]) / "System32/vulkan-1.dll"
                if not loader.is_file():
                    print("Vulkan runtime included. This Windows machine has no Vulkan loader.")
                    continue
            subprocess.run([str(program), "--version"], check=True, env=env, cwd=tmp, timeout=60)
        _launch_desktop(app, env, tmp)


def check_uninstaller(root: Path) -> None:
    """Open the packaged uninstaller on an empty temporary folder. It removes nothing."""
    program = {
        "win32": "Aether/Aether.exe",
        "darwin": "Aether.app/Contents/MacOS/Aether",
    }.get(sys.platform, "Aether/Aether")
    env = dict(os.environ)
    if sys.platform == "linux":
        from aether.removal import only_package

        if not only_package(root):
            raise ValueError("Add new top-level files to the uninstaller's portable list.")
        env["QT_QPA_PLATFORM"] = "offscreen"
    subprocess.run(
        [str(root / program), "--uninstall", "--check"], check=True, env=env, timeout=120
    )


def _macos_activation_stalled(pid: int, tmp: str) -> bool:
    """Collect a small native sample. Symbol processing can outlast the recording."""
    trace = Path(tmp) / f"sample-{pid}.txt"
    try:
        subprocess.run(
            ["/usr/bin/sample", str(pid), "1", "50", "-file", str(trace)],
            check=False,
            timeout=90,
        )
    except (subprocess.TimeoutExpired, OSError) as error:
        # A partial report may still identify the stall. A sampling error
        # must never replace the original process timeout or exit status.
        print(f"Startup diagnostics incomplete: {error}", flush=True)
    try:
        with trace.open(encoding="utf-8", errors="replace") as stream:
            report = stream.read(512 * 1024)
    except OSError:
        return False
    graph = report.partition("Call graph:")[2].partition("Binary Images:")[0]
    graph = graph.partition("Total number in stack")[0]
    print(graph[:8000], flush=True)
    return _waiting_for_window_icon(graph)


def _waiting_for_window_icon(graph: str) -> bool:
    """Recognize a synchronous IconServices wait during Cocoa window activation."""
    # IconServices can block when it first starts or later when it draws an
    # icon. Match the ordered call path instead of a particular icon class.
    for thread in graph.split("Thread_")[1:]:
        header, _, stack = thread.partition("\n")
        if "com.apple.main-thread" not in header:
            continue
        activation = stack.partition("[NSWindow becomeKeyWindow]")[2]
        icons = activation.partition("(in IconServices)")[2]
        return (
            "NSXPCCONNECTION_IS_WAITING_FOR_A_SYNCHRONOUS_REPLY" in icons
            or "xpc_connection_send_message_with_reply_sync" in icons
        )
    return False


def _macos_foreground(command, env, tmp, *, timeout: int) -> bool:
    """Return False only for a confirmed IconServices stall. Other failures propagate."""
    with subprocess.Popen(command, env=env, cwd=tmp) as desktop:
        try:
            result = desktop.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                stalled = _macos_activation_stalled(desktop.pid, tmp)
            finally:
                result = desktop.poll()
                if result is None:
                    desktop.kill()
            # The original launch can finish while sample resolves symbols.
            # In that case its exit status takes precedence over diagnostics.
            if result is None:
                if not stalled:
                    raise
                desktop.wait(timeout=15)
                return False
        if result:
            raise subprocess.CalledProcessError(result, command)
        return True


def _launch_desktop(app: Path, env: dict, tmp: str) -> None:
    """Check the normal GUI path and give build operators actionable timeout details."""
    command = [str(app), "--offline", "--check"]
    if sys.platform != "darwin":
        subprocess.run(command, check=True, env=env, cwd=tmp, timeout=120)
        return
    # Always try normal Cocoa activation first. Keep diagnostics local to
    # this check so a shell override cannot silently select the fallback.
    env = dict(env, QT_QPA_PLATFORM="cocoa")
    env.pop("AETHER_CHECK_INACTIVE", None)
    env.pop("QT_STYLE_OVERRIDE", None)
    if _macos_foreground(command, env, tmp, timeout=75):
        return
    # Fusion can draw Qt controls without using the macOS widget style.
    # Keep the native Cocoa window, normal focus and all startup checks.
    print("IconServices blocked activation. Retrying foreground with Qt Fusion.", flush=True)
    if _macos_foreground(command, dict(env, QT_STYLE_OVERRIDE="Fusion"), tmp, timeout=60):
        return
    print("IconServices blocked both attempts. Retrying with an inactive Cocoa window.", flush=True)
    subprocess.run(
        command,
        check=True,
        env=dict(env, AETHER_CHECK_INACTIVE="1"),
        cwd=tmp,
        timeout=120,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition", choices=("Base", "Full"), required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--wheels", type=Path, help="Local pinned wheels for offline builds")
    parser.add_argument(
        "--archives", type=Path, help="Local pinned engine archives for offline builds"
    )
    args = parser.parse_args()
    target = PLATFORMS.get((platform.system(), platform.machine().lower()))
    if not target:
        parser.error("Use a supported native build machine.")
    output = args.output.absolute()
    output.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix="stage-", dir=output) as temp:
        archive = export.export(export.snapshot("HEAD"), Path(temp), args.edition)
        with zipfile.ZipFile(archive) as source:
            source.extractall(temp)
        tree = Path(temp) / archive.stem
        version = tomllib.loads((tree / "pyproject.toml").read_text("utf-8"))["project"]["version"]
        if archive.stem != f"Aether-{args.edition}-{version}-source":
            raise ValueError("Inconsistent package version.")
        dest = output / f"Aether-{args.edition}-{version}-{target}"
        cmd = [sys.executable, "-I", "scripts/build.py", "--bootstrap", "--output", str(dest)]
        if args.wheels:
            cmd.extend(["--wheels", str(args.wheels.absolute())])
        if args.archives:
            cmd.extend(["--archives", str(args.archives.absolute())])
        else:
            cmd.append("--fetch-engines")
        subprocess.run(cmd, cwd=tree, check=True)
        validate(dest, args.edition)
        check_launch(dest)
        check_uninstaller(dest)
        print(f"Verified {dest.name}", flush=True)


if __name__ == "__main__":
    main()
