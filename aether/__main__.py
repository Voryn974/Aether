"""Aether desktop launcher. Enter any requested isolation before importing Qt."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from . import RELEASE_VERSION, isolation, updater
from .app import Workspace


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="aether", description="Aether local AI workspace")
    parser.add_argument("--version", action="version", version=RELEASE_VERSION)
    parser.add_argument(
        "--check", action="store_true", help="open the desktop and exit after a startup check"
    )
    parser.add_argument(
        "--uninstall", action="store_true", help="choose what to remove from this computer"
    )
    policy = parser.add_mutually_exclusive_group()
    policy.add_argument(
        "--offline",
        action="store_true",
        help="lock out cloud APIs, model downloads, Inbox connections and market feeds",
    )
    policy.add_argument("--isolated", action="store_true", help="Linux private network namespace")
    parser.add_argument("--isolated-ollama", action="store_true", help="start Ollama in isolation")
    parser.add_argument(
        "--isolated-comfy", type=Path, metavar="DIR", help="start ComfyUI in isolation"
    )
    parser.add_argument("--comfy-python", type=Path, metavar="FILE", help="trusted ComfyUI Python")
    parser.add_argument(
        "--models",
        type=Path,
        default=Path.home() / ".aether" / "models",
        help="dedicated private directory for models",
    )
    args = parser.parse_args(argv)
    if (args.isolated_ollama or args.isolated_comfy) and not args.isolated:
        parser.error("Isolated services require --isolated.")
    if args.comfy_python and not args.isolated_comfy:
        parser.error("--comfy-python requires --isolated-comfy.")
    return args


def _alert(message):
    if sys.stderr is not None:
        print(message, file=sys.stderr)
    elif sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, message, "Aether", 16)


def _uninstall(check):
    """Open no workspace, so nothing recreates the files the person deletes."""
    from .uninstall import run

    try:
        if not check:
            return run(Path.home() / ".aether")
        with tempfile.TemporaryDirectory(prefix="aether-check-") as home:
            return run(Path(home) / ".aether", check=True)
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        _alert(f"The uninstaller did not open: {exc}")
        return 1


def main(argv=None):
    args = parse_args(argv)
    if args.uninstall:
        return _uninstall(args.check)
    result = _session(args)
    try:
        # The workspace, profile and local engines have closed by now.
        updater.finish()
    except (OSError, RuntimeError) as exc:
        _alert(f"The update did not start: {exc}")
        return 1
    return result


def _session(args):
    if os.name == "posix":
        os.umask(0o077)
    for name in (
        "QTWEBENGINE_DISABLE_SANDBOX",
        "QTWEBENGINE_CHROMIUM_FLAGS",
        "QTWEBENGINE_REMOTE_DEBUGGING",
        "QTWEBENGINEPROCESS_PATH",
        "SSLKEYLOGFILE",
    ):
        os.environ.pop(name, None)
    app = None
    check_home = None
    try:
        if args.isolated:
            isolation.enter()
        # A packaging check must never read the operator's settings or model
        # index. Keep the real OS home intact for native services on macOS.
        if args.check:
            check_home = tempfile.TemporaryDirectory(prefix="aether-check-")
        data_root = Path(check_home.name) if check_home else Path.home() / ".aether"
        app = Workspace(
            data_root / "models" if check_home else args.models.expanduser().absolute(),
            isolated=args.isolated,
            offline=args.offline,
            data_root=data_root,
        )
        if args.isolated:
            isolation.start_services(
                ollama=args.isolated_ollama,
                comfy=args.isolated_comfy,
                comfy_python=args.comfy_python,
                comfy_config=app.hub.comfy_config,
            )
        from .desktop import run

        return run(app, check=args.check)
    except (ImportError, RuntimeError, OSError, ValueError) as exc:
        _alert(f"Aether could not start: {exc}")
        return 1
    finally:
        if app:
            app.close()
        if args.isolated:
            isolation.shutdown()
        if check_home:
            check_home.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
