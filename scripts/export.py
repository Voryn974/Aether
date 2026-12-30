"""Export clean, independent source packages from a committed Aether Git tree.

Only versioned files enter the archive. Full-only files are omitted from Base
before building so they cannot appear in its desktop bundle.
"""

from __future__ import annotations

import argparse
import io
import re
import stat
import subprocess
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
_ROOT_FILES = {
    "README.md",
    "CHANGELOG.md",
    "SECURITY.md",
    "THIRD_PARTY.md",
    "LICENSE",
    "pyproject.toml",
    "launch.py",
    "requirements.txt",
    "requirements-ocr.txt",
    "build-requirements.txt",
    ".gitignore",
    ".gitattributes",
}
_DIRECTORIES = {"aether", "assets", "companions", "docs", "notices", "scripts"}
_EXCLUDED = {
    ".env",
    ".aether",
    ".git",
    "__pycache__",
    "build",
    "dist",
    ".venv",
    "node_modules",
    "local.properties",
}
_BLOCK = re.compile(r"<!-- full:start -->.*?<!-- full:end -->", re.DOTALL)
_PLANNER_PY = {
    "health_packet",
    "health_transfer",
    "meal_schema",
    "nutrition",
    "label_parser",
    "label_scan",
    "planner",
    "planner_api",
    "reminder_alerts",
    "reminders",
}
_PLANNER_UI = {
    "daily-tips",
    "daily-plan",
    "daily-board",
    "calendar-conflicts",
    "progression",
    "calendar",
    "dates",
    "food",
    "insights",
    "health-transfer",
    "journal",
    "label",
    "meals",
    "meal-data",
    "meal-week",
    "pantry-data",
    "pantry",
    "planner",
    "planner-ai",
    "quick",
    "reminders",
    "schedule-parser",
    "workouts",
}
_PLANNER_DOCS = {
    "insights",
    "journal",
    "label-parsing",
    "labels",
    "meals",
    "nutrition",
    "planner",
    "workouts",
    "wearables",
}


def development_only(path: PurePosixPath) -> bool:
    """Apply the archive rules even when handed an unfiltered Git tree."""
    return (
        path.parts[:1] == (".github",)
        or any(part.lower() in {"tests", "test", "fixtures", "__tests__"} for part in path.parts)
        or path.as_posix() == "companions/android/verify.py"
        or path.name.startswith("test_")
        or path.name.endswith(("_smoke.py", ".test.mjs", ".test.js", "_test.py"))
    )


def _allowed(path: PurePosixPath) -> bool:
    if path.is_absolute() or ".." in path.parts or "\\" in str(path) or not path.parts:
        return False
    if development_only(path):
        return False
    if len(path.parts) == 1:
        return path.name in _ROOT_FILES
    if path.parts[0] not in _DIRECTORIES or _EXCLUDED.intersection(path.parts):
        return False
    # App settings, key files, model indexes and run histories are never
    # release data. Native asset catalog manifests are the only JSON we ship.
    if path.suffix.lower() == ".json":
        return (
            path.parts[:2] == ("companions", "ios")
            and "Assets.xcassets" in path.parts
            and path.name == "Contents.json"
        )
    return (
        path.suffix.lower()
        in {
            ".css",
            ".entitlements",
            ".html",
            ".icns",
            ".ico",
            ".iss",
            ".java",
            ".js",
            ".kts",
            ".md",
            ".mjs",
            ".pbxproj",
            ".plist",
            ".png",
            ".py",
            ".svg",
            ".swift",
            ".traineddata",
            ".txt",
            ".woff2",
            ".xcconfig",
            ".xcscheme",
            ".xml",
        }
        or path.name == ".gitignore"
    )


def only_full(path: PurePosixPath) -> bool:
    parent = path.parent.as_posix()
    return (
        path.parts[0] == "companions"
        or parent == "aether/tessdata"
        or (parent == "aether" and path.stem in _PLANNER_PY)
        or (parent == "aether/ui" and path.stem in _PLANNER_UI)
        or (parent == "docs" and path.stem in _PLANNER_DOCS)
        or (parent == "docs/screenshots" and path.stem.startswith("full-"))
        or path.name == "requirements-ocr.txt"
        or (parent == "notices" and path.name.startswith("OCR-"))
    )


def base_version(path: PurePosixPath, data: bytes) -> bytes:
    if path.suffix not in (".md", ".html", ".toml") and str(path) != "aether/edition.py":
        return data
    text = data.decode("utf-8")
    if path.suffix in (".md", ".html"):
        text = _BLOCK.sub("", text)
        if "<!-- full:" in text:
            raise ValueError(f"Unbalanced edition block in {path}.")
    if path.name == "index.html":
        text = text.replace(
            'data-workspace="planner" data-page="today"', 'data-workspace="ai" data-page="chat"'
        )
        if 'id="rail"' in text or 'id="today"' in text:
            raise ValueError("Full controls are still present in Base.")
    elif path.name == "edition.py":
        text = text.replace("FULL = True", "FULL = False")
        if "FULL = False" not in text:
            raise ValueError("The Base edition flag is missing.")
    elif path.name == "pyproject.toml":
        text = re.sub(r"(?m)^ocr = .*\n", "", text)
        text = re.sub(r',\s*"tessdata/\*"', "", text)
    elif path.name == "README.md":
        text = text.replace("# Aether\n", "# Aether Base\n", 1)
    return text.encode("utf-8")


def snapshot(ref: str) -> dict[PurePosixPath, bytes]:
    tree = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", ref + "^{tree}"], cwd=ROOT, text=True
    ).strip()
    if not re.fullmatch(r"[a-f0-9]{40,64}", tree):
        raise ValueError("Expected a Git tree.")
    raw = subprocess.check_output(["git", "archive", "--format=zip", tree], cwd=ROOT)
    files = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            path = PurePosixPath(info.filename)
            if development_only(path):
                continue
            if not _allowed(path) or stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError(f"Review unexpected file before releasing: {path}")
            files[path] = archive.read(info)
    return files


def export(files: dict[PurePosixPath, bytes], folder: Path, edition: str) -> Path:
    if edition not in ("Base", "Full"):
        raise ValueError("Choose Base or Full.")
    if edition == "Full" and PurePosixPath("aether/planner.py") not in files:
        raise ValueError("Full needs the original repository with planner sources.")
    version = re.search(
        rb'__version__ = "([0-9]+\.[0-9]+\.[0-9]+)"', files[PurePosixPath("aether/__init__.py")]
    )
    if not version:
        raise ValueError("Expected a release version.")
    name = f"Aether-{edition}-{version[1].decode()}-source"
    folder.mkdir(parents=True, exist_ok=True)
    destination = folder / (name + ".zip")
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, original in sorted(files.items()):
            if development_only(path) or (edition == "Base" and only_full(path)):
                continue
            data = base_version(path, original) if edition == "Base" else original
            member = zipfile.ZipInfo(f"{name}/{path.as_posix()}", date_time=(2026, 1, 1, 0, 0, 0))
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            archive.writestr(member, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", default="HEAD", help="Git commit or tree to export")
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "source")
    parser.add_argument("--edition", choices=("Base", "Full", "both"), default="both")
    args = parser.parse_args()
    try:
        files = snapshot(args.ref)
        for choice in ("Base", "Full") if args.edition == "both" else (args.edition,):
            print(export(files, args.output, choice))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
