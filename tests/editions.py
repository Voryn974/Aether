"""Check both source exports at HEAD from a trusted, clean Linux checkout.

Run python -B -m tests.editions [--jobs 2] as an ordinary user. Install the
desktop and OCR dependencies, Git and Node.js 24.2+ beforehand. Private Linux
user and network namespaces are required. There is no network fallback.
Qt runs offscreen. Run the optional kernel check separately from a normal shell
to avoid nesting namespaces (see docs/isolation.md). Native installers and
the historical upgrade rehearsal are separate checks.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from aether import isolation
from scripts import export
from scripts.desktop_build import check_path

# These tests import Full-only modules or require the planner UI. All other
# tests run in both copies, including tests which adapt to the current edition.
FULL_ONLY = {
    "test_daily.py",
    "test_health_transfer.py",
    "test_label_parser.py",
    "test_label_scan.py",
    "test_meal_week.py",
    "test_nutrition.py",
    "test_planner.py",
    "test_reminders.py",
    "daily_plan.test.mjs",
    "meal_data.test.mjs",
    "schedule_parser.test.mjs",
    "daily_review_smoke.py",
    "focus_lock_smoke.py",
    "health_transfer_smoke.py",
    "insights_smoke.py",
    "journal_smoke.py",
    "label_smoke.py",
    "meal_week_smoke.py",
    "meals_smoke.py",
    "planner_review_smoke.py",
    "planner_smoke.py",
    "reminders_smoke.py",
    "workouts_smoke.py",
}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=export.ROOT)


def cases(commit):
    """Git archive deliberately excludes tests. Read only committed source blobs."""
    result = {}
    for record in git("ls-tree", "-z", commit + ":tests").split(b"\0"):
        if not record:
            continue
        metadata, name = record.decode("utf-8").split("\t", 1)
        mode, kind, oid = metadata.split()
        if kind == "tree" and name in {"linux_accessibility", "upgrade"}:
            continue  # Run these independent, platform-specific rehearsals separately.
        if (
            kind != "blob"
            or mode not in {"100644", "100755"}
            or not re.fullmatch(r"[a-z0-9_]+(?:\.test)?\.(py|mjs)", name)
        ):
            raise ValueError("Unexpected item under tests. Review the test inventory.")
        result[name] = git("cat-file", "blob", oid)
    required = FULL_ONLY | {"__init__.py", "suite.py", "test_distribution.py", "desktop_smoke.py"}
    if missing := required - result.keys():
        raise ValueError(f"Review missing test sources: {sorted(missing)}")
    return result


def unpack(archive, files, edition):
    """Verify each member against the source tree before making a writable test copy."""
    root = archive.with_suffix("")
    base = edition == "Base"
    expected = {
        f"{root.name}/{path}": path for path in files if not base or not export.only_full(path)
    }
    verified = {}
    with zipfile.ZipFile(archive) as bundle:
        members = bundle.infolist()
        if len(members) != len(expected) or set(bundle.namelist()) != expected.keys():
            raise ValueError(f"Unexpected, repeated or missing files in {edition}")
        for member in members:
            path = expected[member.filename]
            check_path(path)
            if not export._allowed(path) or not stat.S_ISREG(member.external_attr >> 16):
                raise ValueError(f"Unexpected file in {edition}: {path}")
            source = files[path]
            data = export.base_version(path, source) if base else source
            if member.file_size != len(data):
                raise ValueError(f"Size mismatch in {edition}: {path}")
            verified[path] = bundle.read(member)
            if verified[path] != data:
                raise ValueError(f"Source mismatch in {edition}: {path}")
    root.mkdir(mode=0o700)
    for relative, data in verified.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return root


def exercise(root, edition, tests, node, jobs):
    home = root.parent / (edition + "-home")
    home.mkdir(mode=0o700)
    env = {
        "PATH": os.defpath,
        "LANG": "C.UTF-8",
        "HOME": str(home),
        "TMPDIR": str(home),
        "XDG_CONFIG_HOME": str(home / "config"),
        "XDG_CACHE_HOME": str(home / "cache"),
        "XDG_DATA_HOME": str(home / "data"),
        "XDG_RUNTIME_DIR": str(home),
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "QT_QPA_PLATFORM": "offscreen",
        "QT_QUICK_BACKEND": "software",
    }

    def run(*args):
        print(edition, *args[:4], flush=True)
        subprocess.run(args, cwd=root, env=env, check=True)

    # Start and check the README before adding anything to this extracted copy.
    run(sys.executable, "-m", "aether", "--offline", "--check")
    run(node, "scripts/update_guide.mjs", "--check")
    directory = root / "tests"
    directory.mkdir()
    for name, data in tests.items():
        if edition == "Full" or name not in FULL_ONLY:
            (directory / name).write_bytes(data)
    scripts = sorted(p.relative_to(root).as_posix() for p in directory.glob("*.mjs"))
    if not scripts:
        raise ValueError("No JavaScript tests selected.")
    # Discovery includes tests.test_distribution. The child already has a
    # private loopback, so omit the optional second namespace probe here.
    run(sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v")
    run(node, "--test", *scripts)
    run(sys.executable, "-m", "tests.suite", "--offscreen", "--jobs", str(jobs))


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--jobs", type=int, choices=(1, 2), default=1, help="Concurrent Qt checks")
    args = parser.parse_args()
    if not __debug__ or sys.platform != "linux":
        parser.error("Use Linux with Python assertions enabled.")
    git_path, node = shutil.which("git"), shutil.which("node")
    if not git_path or not node:
        parser.error("Install Git, Node.js 24.2+ and the pinned desktop and OCR dependencies.")
    node = str(Path(node).absolute())
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="aether-editions-") as tmp:
        folder = Path(tmp).resolve()
        os.environ.clear()
        os.environ.update(
            HOME=str(folder),
            PATH=os.pathsep.join((str(Path(git_path).absolute().parent), os.defpath)),
            LANG="C.UTF-8",
            GIT_ALLOW_PROTOCOL="",
            GIT_CONFIG_NOSYSTEM="1",
            GIT_NO_LAZY_FETCH="1",
            GIT_TERMINAL_PROMPT="0",
        )
        isolation.enter()
        subprocess.run(
            [sys.executable, "-I", "-B", "-c", "import tesserocr"], cwd=folder, check=True
        )
        version = subprocess.check_output([node, "--version"], text=True).strip()
        match = re.fullmatch(r"v(\d+)\.(\d+)\.\d+", version)
        if not match or tuple(map(int, match.groups())) < (24, 2):
            parser.error("Use Node.js 24.2 or later.")
        commit = git("rev-parse", "--verify", "HEAD^{commit}").decode().strip()
        python = sys.version.split()[0]
        print(f"Checking {commit} with Python {python} and Node {version}", flush=True)
        files = export.snapshot(commit)
        tests = cases(commit)
        roots = {}
        for edition in ("Base", "Full"):
            archive = export.export(files, folder, edition)
            roots[edition] = unpack(archive, files, edition)
        for edition, root in roots.items():
            exercise(root, edition, tests, node, args.jobs)
    print("PASS. Both editions checked. Temporary copies removed.", flush=True)


if __name__ == "__main__":
    main()
