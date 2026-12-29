"""Run a desktop walkthrough in a separate display, D-Bus session and home."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    if not sys.platform.startswith("linux") or not __debug__:
        raise SystemExit("Use a Linux development environment with Python assertions enabled.")
    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory(prefix="aether-access-") as home:
        # Keep the user's display, accessibility bus, account settings and
        # application data out of this test. Do not install or start a reader.
        env = {
            "HOME": home,
            "XDG_RUNTIME_DIR": home,
            "AETHER_PRIVATE_TEST_HOME": home,
            "PATH": os.environ["PATH"],
            "LANG": "C.UTF-8",
            "QT_QPA_PLATFORM": "xcb",
            "QT_QUICK_BACKEND": "software",
            "LIBGL_ALWAYS_SOFTWARE": "1",
            "QT_LINUX_ACCESSIBILITY_ALWAYS_ON": "1",
            "QTWEBENGINE_CHROMIUM_FLAGS": "--force-renderer-accessibility",
        }
        if "GI_TYPELIB_PATH" in os.environ:
            env["GI_TYPELIB_PATH"] = os.environ["GI_TYPELIB_PATH"]
        subprocess.run(
            [
                "dbus-run-session",
                "--",
                "xvfb-run",
                "-a",
                "--server-args=-screen 0 1560x1000x24 -nolisten tcp",
                sys.executable,
                "-B",
                "-m",
                "tests.linux_accessibility.walk",
            ],
            cwd=root,
            env=env,
            check=True,
        )


if __name__ == "__main__":
    main()
