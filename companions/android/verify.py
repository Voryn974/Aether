"""Offline sanity checks for the companion. No device or health store required."""

import argparse
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MAIN = ROOT / "app/src/main"
SOURCE = MAIN / "java/org/aetherstudio/health"
ANDROID = "{http://schemas.android.com/apk/res/android}"


def check_manifest():
    manifest = ET.parse(MAIN / "AndroidManifest.xml").getroot()
    allowed = {"EXERCISE", "SLEEP", "RESTING_HEART_RATE", "HEART_RATE_VARIABILITY"}
    permissions = {
        el.get(ANDROID + "name") for el in manifest if el.tag.startswith("uses-permission")
    }
    expected = {"android.permission.health.READ_" + key for key in allowed}
    app = manifest.find("application")
    if permissions != expected or app is None:
        raise RuntimeError("Unexpected application permissions")
    if any(app.get(ANDROID + key) != "false" for key in ("allowBackup", "usesCleartextTraffic")):
        raise RuntimeError("Expected backups and cleartext disabled")
    if any(node.tag in {"service", "receiver", "provider"} for node in app):
        raise RuntimeError("Unexpected application component")
    alias = app.find("activity-alias")
    if (
        alias is None
        or alias.get(ANDROID + "permission") != "android.permission.START_VIEW_PERMISSION_USAGE"
    ):
        raise RuntimeError("Expected protected Health Connect privacy activity")
    ET.parse(MAIN / "res/drawable/health.xml")
    print("Manifest and vector XML checks passed.", flush=True)


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--android-jar", type=Path, help="Android 14 (API 34) android.jar")
    args = parser.parse_args()
    check_manifest()
    java = shutil.which("java")
    javac = shutil.which("javac")
    if not java:
        raise RuntimeError("Install JDK 17 or later for these checks")
    compiler = [javac] if javac else [java, "-m", "jdk.compiler/com.sun.tools.javac.Main"]
    compiler.extend(
        ["-source", "17", "-target", "17", "-proc:none", "-Xlint:all,-options", "-Werror"]
    )
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=build) as output:
        compiler.extend(["-d", output])
        core = [SOURCE / f"{name}.java" for name in ("ExportData", "Review", "ProtectedExport")]
        tests = [ROOT / "tests" / f"{name}Test.java" for name in ("ExportData", "ProtectedExport")]
        subprocess.run([*compiler, *core, *tests], check=True)
        for test in tests:
            subprocess.run(
                [java, "-cp", output, f"org.aetherstudio.health.{test.stem}"], check=True
            )
        if args.android_jar:
            if not args.android_jar.is_file():
                raise RuntimeError("Provide an Android 14 android.jar")
            subprocess.run(
                [*compiler, "-classpath", args.android_jar, *sorted(SOURCE.glob("*.java"))],
                check=True,
            )
            print("Android API compilation passed.")


if __name__ == "__main__":
    run()
