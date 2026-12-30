"""Check local Aether revisions in order, using only synthetic workspaces on Linux."""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import runpy
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

STAGES = ("legacy", "profiles", "studio", "planner", "transfer")
EDITIONS = ("Base", "Full")
WORKER = Path(__file__).resolve().with_name("worker.py")


def environment(home):
    return {
        "PATH": "/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "HOME": str(home),
        "TMPDIR": str(home),
        "XDG_CONFIG_HOME": str(home / "config"),
        "XDG_CACHE_HOME": str(home / "cache"),
        "XDG_DATA_HOME": str(home / "share"),
    }


def stage(repo, ref, folder):
    """Use each revision's own edition rules. Never check out or fetch a ref."""

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args])

    try:
        commit = (
            git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
        )
        print(folder.name, commit[:12], flush=True)
        raw = git("archive", "--format=tar", commit, "aether/*.py", "scripts/export.py")
    except subprocess.CalledProcessError:
        raise SystemExit(
            f"Cannot read --{folder.name}. Supply an available local Aether revision."
        ) from None
    source = folder / "source"
    with tarfile.open(fileobj=io.BytesIO(raw)) as tree:
        for entry in tree:
            if entry.isdir():
                continue
            if not entry.isfile() or not re.fullmatch(
                r"(aether/[a-z_0-9]+|scripts/export)\.py", entry.name
            ):
                raise ValueError("Expected plain Aether Python modules.")
            target = source / entry.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(tree.extractfile(entry).read())

    # Create a private user and network namespace once. All workers inherit it.
    if folder.name == "legacy":
        runpy.run_path(str(source / "aether/isolation.py"))["enter"]()
    export = runpy.run_path(str(source / "scripts/export.py"))
    for edition in EDITIONS:
        (folder / edition / "aether").mkdir(parents=True)
        for file in (source / "aether").glob("*.py"):
            path = file.relative_to(source)
            if edition == "Base" and export["only_full"](path):
                continue
            content = file.read_bytes()
            if edition == "Base":
                content = export["base_version"](path, content)
            (folder / edition / path).write_bytes(content)


def run(version, edition, home, operation, **request):
    """Keep passwords and record snapshots off the command line and out of logs."""
    home.mkdir(parents=True, exist_ok=True)
    process = subprocess.run(
        [sys.executable, "-I", "-B", str(WORKER)],
        cwd=version / edition,
        env=environment(home),
        input=json.dumps({"operation": operation, **request}),
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    if process.returncode:
        print(process.stderr, file=sys.stderr)
        raise RuntimeError(f"{version.name} {edition} failed during {operation}")
    return json.loads(process.stdout)


def base_first(profiles, original, standard):
    """A Full user may copy Standard to Base before realizing the planner is separate."""
    home = original.with_name("base-first")
    shutil.copytree(original, home)
    db = home / ".aether" / "planner.sqlite3"
    before = db.read_bytes()
    shared = {k: v for k, v in standard.items() if k != "planner"}
    password = secrets.token_urlsafe(20)
    copied = run(profiles, "Base", home, "create", expected=shared, password=password)
    run(profiles, "Full", home, "verify", password=password, **copied)
    if before != db.read_bytes():
        raise AssertionError("A Base copy changed the original Standard database")
    run(profiles, "Full", home, "standard", expected=standard)
    recovery = secrets.token_urlsafe(20)
    full = run(profiles, "Full", home, "create", expected=standard, password=recovery)
    run(profiles, "Full", home, "verify", password=recovery, **full)
    run(profiles, "Base", home, "verify", password=password, **copied)
    print("Base-first copy left the original Full planner recoverable.", flush=True)


def check_rollback(older, latest, edition, home, file, password, snapshot, restored):
    """Recover the pre-upgrade archive separately. Never downgrade the live profile."""
    edited = run(latest, edition, home, "edit", password=password, **restored)
    assert edited["expected"]["instructions"] != snapshot["expected"]["instructions"]
    rollback = home.parent / f"{edition}-rollback-{older.name}"
    recovered = run(
        older,
        edition,
        rollback,
        "restore",
        password=password,
        backup=file.name,
        **snapshot,
    )
    recovered.pop("checked")
    assert recovered["uid"] != restored["uid"]
    run(older, edition, rollback, "verify", password=password, **recovered)
    run(latest, edition, home, "verify", password=password, **edited)
    print(edition, older.name, "backup reopened separately after a candidate edit.", flush=True)


def check(versions, edition):
    legacy, profiles, *later = versions
    latest = later[-1]
    other = "Full" if edition == "Base" else "Base"
    homes = legacy.parent / "homes"
    live = homes / edition
    standard = run(legacy, edition, live, "seed")
    direct = homes / (edition + "-direct")
    shutil.copytree(live, direct)
    if edition == "Full":
        base_first(profiles, direct, standard)
    direct_secret = secrets.token_urlsafe(20)
    copied = run(latest, edition, direct, "create", expected=standard, password=direct_secret)
    run(latest, edition, direct, "verify", password=direct_secret, **copied)
    print(edition, "direct upgrade and locked reopen passed.", flush=True)

    password = secrets.token_urlsafe(20)
    file_password = secrets.token_urlsafe(20)
    backups = []
    saved = {"expected": standard}
    for version in [profiles, *later]:
        run(version, edition, live, "standard", expected=standard)
        previous = password
        if version.name == "studio":
            password = secrets.token_urlsafe(20)
        operation = "create" if version == profiles else "advance"
        file = legacy.parent / f"{edition}-{version.name}.aether"
        saved = run(
            version,
            edition,
            live,
            operation,
            password=previous,
            next_password=password,
            backup=file.name,
            **saved,
        )
        run(version, edition, live, "verify", password=password, previous=previous, **saved)
        backups.append((version, file, file.read_bytes(), password, saved))
        if version.name == "transfer":
            # A newer candidate must also read files made by the original transfer release.
            items = run(
                version,
                edition,
                live,
                "export",
                password=password,
                file_password=file_password,
                **saved,
            )

        # Edit a copy in the opposite edition. Full-only documents must survive a Base write.
        copy = homes / f"{edition}-via-{other}-{version.name}"
        shutil.copytree(live, copy)
        edited = run(version, other, copy, "edit", password=password, **saved)
        run(version, edition, copy, "verify", password=password, **edited)
        print(edition, version.name, "reopened and edited through", other, flush=True)

    run(
        latest,
        other,
        homes / (edition + "-recipient"),
        "import",
        password=secrets.token_urlsafe(20),
        file_password=file_password,
        items=items,
    )
    checked = 0
    for version, file, original, secret, snapshot in backups:
        home = homes / f"{edition}-restore-{version.name}"
        # Recover the oldest backup alongside a newer copy of the same profile.
        # The current password must not unlock this earlier backup, and neither
        # a failed nor a successful restore may replace the newer copy.
        options = {}
        if version == profiles:
            shutil.copytree(live, home)
            options["rotated_password"] = password
        restored = run(
            latest,
            edition,
            home,
            "restore",
            password=secret,
            backup=file.name,
            **snapshot,
            **options,
        )
        if restored.pop("checked"):
            checked += 1
        run(latest, edition, home, "verify", password=secret, **restored)
        if version.name in ("transfer", "prerelease") and latest.name == "candidate":
            check_rollback(version, latest, edition, home, file, secret, snapshot, restored)
        if version == profiles:
            run(latest, edition, home, "verify", password=password, **saved)
        if file.read_bytes() != original:
            raise AssertionError(f"{version.name} backup changed during recovery")
    run(latest, edition, live, "verify", password=password, **saved)
    run(latest, edition, live, "standard", expected=standard)
    if checked:
        assert checked == len(backups)
        print(edition, "verified", checked, "backups with the locked picker.", flush=True)
    else:
        print(edition, "skipped Check backup on a revision without that action.", flush=True)
    print(edition, "project transfer and", len(backups), "restored backups passed.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    for name in STAGES:
        parser.add_argument("--" + name, required=True, metavar="REF")
    parser.add_argument("--prerelease", metavar="REF", help="Optional 1.0 prerelease to upgrade")
    parser.add_argument("--candidate", metavar="REF", help="Optional final upgrade")
    args = parser.parse_args()
    repo = args.repo.resolve()
    if args.prerelease and not args.candidate:
        parser.error("Choose the --candidate that upgrades the prerelease.")
    names = (*STAGES, *(name for name in ("prerelease", "candidate") if getattr(args, name)))
    for name in names:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./-]{0,160}", getattr(args, name)):
            parser.error("Use a trusted local commit ID, branch or tag.")
    if not __debug__:
        parser.error("Run without optimization so the checks are active.")
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="aether-upgrade-") as scratch:
        root = Path(scratch).resolve()
        os.environ.clear()
        os.environ.update(
            environment(root),
            GIT_ALLOW_PROTOCOL="",
            GIT_NO_LAZY_FETCH="1",
            GIT_TERMINAL_PROMPT="0",
            GIT_CONFIG_NOSYSTEM="1",
        )
        versions = [root / name for name in names]
        for folder in versions:
            stage(repo, getattr(args, folder.name), folder)
        for edition in EDITIONS:
            check(versions, edition)
    print("PASS. Temporary code, workspaces and backups removed.")


if __name__ == "__main__":
    main()
