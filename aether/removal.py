"""Find and delete exactly what Aether stored on this device.

The uninstaller shows a plan first and deletes only the files in that plan. It
works from names Aether itself writes. Anything else inside Aether's folder is
left alone and reported, and links are never followed, so a vault, a model
folder on another drive or a file someone put here by hand survives.
"""

from __future__ import annotations

import json
import os
import re
import stat
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

from .credential_store import KeyNotSaved, KeySettings
from .edition import FULL
from .model_files import COMFY_FOLDERS, LOCAL_SOURCE

EDITION = "Full" if FULL else "Base"
OTHER = "Base" if FULL else "Full"

_TEMPORARY = r"\.(?:{})-[0-9a-f]{{24}}\.tmp"
_SETTINGS = ("appearance", "instructions", "committees", "updates", "cloud-keys", "menu")
_ROOT = {
    "settings": re.compile(
        rf"(?:{'|'.join(_SETTINGS)})\.json|menu\.lock|{_TEMPORARY.format('|'.join(_SETTINGS))}"
    ),
    # Base leaves these alone while it runs, so Base must also name them here.
    "records": re.compile(
        r"paper-journal\.(?:json|lock)|reminders\.json|planner\.sqlite3(?:-journal|-wal|-shm)?"
        rf"|\.planner-[a-z0-9_]{{8}}\.tmp|{_TEMPORARY.format('paper-journal|reminders')}"
    ),
}
_PROFILE = re.compile(rf"[0-9a-f]{{32}}\.(?:aether|lock)|{_TEMPORARY.format('[0-9a-f]{32}')}")
_UPDATE = re.compile(rf"Aether-{EDITION}-[0-9][\w.-]*|[0-9a-f]{{64}}\.(?:part|json)|setup\.log")
_WEIGHTS = re.compile(r".+-([0-9a-f]{16})\.(?:safetensors|gguf)", re.I)
_LIBRARY = re.compile(r"aether_paths\.yaml|chat-limits\.json|tmp[a-z0-9_]{8}\.(?:part|key)")
_STAGING = re.compile(r"\.(?:checkpoint|aether-import)-[a-z0-9_]{8}")
_STAGED = re.compile(r"(?:weights|index)\.part")
_INDEX = re.compile(r"[0-9a-f]{64}\.(?:json|part)|publish\.lock|tmp[a-z0-9_]{8}\.part")


@dataclass(frozen=True)
class Item:
    path: Path
    size: int
    identity: tuple[int, ...]


@dataclass
class Group:
    """One choice in the uninstaller. `saved` marks work that cannot be recreated."""

    key: str
    title: str
    detail: str
    saved: bool = True
    items: list[Item] = field(default_factory=list)
    folders: list[Path] = field(default_factory=list)
    accounts: list[tuple[str, str]] = field(default_factory=list)

    @property
    def size(self):
        return sum(item.size for item in self.items)

    @property
    def found(self):
        return bool(self.items or self.accounts)


@dataclass
class Plan:
    root: Path
    groups: list[Group]
    kept: list[Path]
    blocked: str = ""
    unread: str = ""  # Why saved keys could not be listed.

    def group(self, key):
        return next(group for group in self.groups if group.key == key)


def _identity(info):
    # Inode numbers are reused and databases are written in place, so the size
    # and time matter too. Newer work was never reviewed.
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _plain(info, *, directory=False):
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    return kind(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _entries(folder: Path):
    """List one real folder. A missing folder is empty, a link raises ValueError."""
    try:
        if not _plain(folder.lstat(), directory=True):
            raise ValueError("Aether does not follow links.")
        return sorted(folder.iterdir())
    except FileNotFoundError:
        return []


class _Scan:
    def __init__(self):
        self.kept = []

    def folder(self, path, group=None):
        """Return a folder's entries, or keep it whole when it is a link or unreadable."""
        try:
            entries = _entries(path)
        except (OSError, ValueError):
            self.kept.append(path)
            return []
        if group is not None and os.path.lexists(path):
            group.folders.append(path)
        return entries

    def file(self, path, group):
        try:
            info = path.lstat()
        except OSError:
            self.kept.append(path)
            return
        if _plain(info):
            group.items.append(Item(path, info.st_size, _identity(info)))
        else:
            self.kept.append(path)

    def matching(self, folder, group, pattern):
        for path in self.folder(folder, group):
            if pattern.fullmatch(path.name):
                self.file(path, group)
            else:
                self.kept.append(path)

    def index(self, folder, managed, added):
        """Sort the library's records and return the IDs of models it downloaded."""
        downloaded = set()
        for path in self.folder(folder, managed):
            if not _INDEX.fullmatch(path.name):
                self.kept.append(path)
                continue
            source = _source(path) if path.suffix == ".json" else None
            if source and source != LOCAL_SOURCE:
                downloaded.add(path.stem[:16])
            self.file(path, added if source == LOCAL_SOURCE else managed)
        return downloaded

    def library(self, folder, managed, added, downloaded):
        for path in self.folder(folder, managed):
            if _is_folder(path):
                if _STAGING.fullmatch(path.name):
                    self.matching(path, managed, _STAGED)
                else:
                    self.library(path, managed, added, downloaded)
                continue
            # An imported checkpoint has the same kind of name as a download.
            # Without a record that says it was downloaded, it counts as added.
            name = _WEIGHTS.fullmatch(path.name)
            ours = name and name[1].lower() in downloaded
            self.file(path, managed if ours else added)


def _source(record):
    """The repository in one library record, or None when it cannot be read."""
    try:
        info = record.lstat()
        if not _plain(info) or info.st_size > 8192:
            return None
        source = json.loads(record.read_text("utf-8"))["repo"]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None
    return source if isinstance(source, str) else None


def _is_folder(path):
    try:
        return _plain(path.lstat(), directory=True)
    except OSError:
        return False


def scan(root: Path, credentials=None) -> Plan:
    """List everything Aether recognizes below its data folder. Nothing is changed."""
    root = Path(root).absolute()
    groups = {
        group.key: group
        for group in (
            Group(
                "updates",
                "Leftover update files",
                f"Installers that Aether {EDITION} downloaded and no longer needs",
                saved=False,
            ),
            Group(
                "settings",
                "Settings",
                "Appearance, custom instructions, model groups and update choices",
            ),
            Group(
                "records",
                "Standard workspace records",
                "Paper trades and the planner: calendar, meals, workouts and journal",
            ),
            Group(
                "profiles",
                "Protected profiles",
                "Encrypted profiles and the chats saved in them",
            ),
            Group(
                "keys",
                "Saved API keys",
                f"Cloud keys in {_store(credentials)} and whether Aether keeps new ones",
            ),
            Group(
                "models",
                "Downloaded models",
                "Models, checkpoints and paused downloads from the model library",
            ),
            Group(
                "added",
                "Models you added yourself",
                "Imported files and anything you placed in the model library",
            ),
        )
    }
    plan = Plan(root, list(groups.values()), [])
    _scan_files(plan, groups)
    # A saved key is not in the data folder, so look for it even without one.
    try:
        groups["keys"].accounts = _accounts(credentials, groups["profiles"])
    except RuntimeError as error:
        plan.unread = str(error)
    _place_key_choice(plan, groups)
    return plan


def _place_key_choice(plan, groups):
    """Tie the "Keep keys on this device" choice to the keys it covers.

    Without its file, Aether would go back to saving keys. So it goes only with
    the keys, and stays when they could not be listed.
    """
    settings = groups["settings"]
    choice = [item for item in settings.items if item.path.name == KeySettings.name]
    if not choice or not (groups["keys"].accounts or plan.unread):
        return
    settings.items = [item for item in settings.items if item not in choice]
    if plan.unread:
        plan.kept += [item.path for item in choice]
    else:
        groups["keys"].items = choice


def _scan_files(plan, groups):
    root = plan.root
    if str(root).startswith(("//", "\\\\")):
        plan.blocked = "Aether’s data folder is on a network drive, so it is left alone."
        return
    try:
        entries = _entries(root)
    except ValueError:
        plan.blocked = "Aether’s data folder is a link to another place, so it is left alone."
        return
    except OSError:
        plan.blocked = "Aether’s data folder cannot be read, so it is left alone."
        return

    look = _Scan()
    for path in entries:
        key = next((key for key, names in _ROOT.items() if names.fullmatch(path.name)), None)
        if key:
            look.file(path, groups[key])
        elif path.name == "profiles":
            look.matching(path, groups["profiles"], _PROFILE)
        elif path.name == "updates":
            for folder in look.folder(path, groups["updates"]):
                if folder.name == EDITION:
                    look.matching(folder, groups["updates"], _UPDATE)
                else:
                    look.kept.append(folder)
        elif path.name == "models":
            _scan_models(look, path, groups["models"], groups["added"])
        else:
            look.kept.append(path)
    plan.kept = look.kept


def _scan_models(look, folder, managed, added):
    entries = look.folder(folder, managed)
    index = folder / ".index"
    downloaded = look.index(index, managed, added) if index in entries else set()
    for path in entries:
        if path == index:
            continue
        if path.name == ".downloads":
            look.matching(path, managed, _INDEX)
        elif path.name in (*COMFY_FOLDERS, "gguf"):
            look.library(path, managed, added, downloaded)
        elif _STAGING.fullmatch(path.name) and _is_folder(path):
            look.matching(path, managed, _STAGED)
        elif _LIBRARY.fullmatch(path.name):
            look.file(path, managed)
        else:
            look.kept.append(path)


def _store(credentials):
    return getattr(credentials, "name", "") or "the system credential store"


def _accounts(credentials, profiles):
    """Find saved keys without reading them. Profile IDs come from their file names."""
    if credentials is None or not credentials.name:
        return []
    ids = {item.path.stem for item in profiles.items if item.path.suffix == ".aether"}
    return credentials.saved(["default", *sorted(ids)])


@dataclass
class Outcome:
    removed: int = 0
    freed: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)
    # The approved choices that are still there. Another attempt covers only these.
    remaining: list[Group] = field(default_factory=list)


def remove(plan: Plan, keys, credentials=None, report=lambda done, total, label: None) -> Outcome:
    """Delete the chosen groups. Every failure is recorded and the rest continues."""
    outcome = Outcome()
    chosen = [group for group in plan.groups if group.key in keys]
    if plan.blocked and any(group.items for group in chosen):
        raise ValueError(plan.blocked)
    total = sum(len(group.items) + len(group.accounts) for group in chosen)
    done = 0
    for group in chosen:
        report(done, total, group.title)
        left = replace(group, items=[], accounts=[])
        outcome.remaining.append(left)
        for profile, provider in group.accounts:
            try:
                credentials.perform("delete", profile, provider)
                outcome.removed += 1
            except KeyNotSaved:
                pass  # Already gone.
            except Exception as error:
                outcome.failed.append((f"Saved {provider} key", str(error)))
                left.accounts.append((profile, provider))
            done += 1
            report(done, total, group.title)
        for item in group.items:
            if left.accounts:
                left.items.append(item)  # A key is still saved, so its choice stays too.
                continue
            try:
                _delete(plan.root, item)
                outcome.removed += 1
                outcome.freed += item.size
            except FileNotFoundError:
                pass  # Already gone, which is what was asked for.
            except (OSError, ValueError) as error:
                outcome.failed.append((str(item.path), _reason(error)))
                left.items.append(item)
            done += 1
            report(done, total, group.title)
    # Remove only folders that are now empty. The deepest go first.
    folders = {folder for group in chosen for folder in group.folders}
    for folder in sorted(folders, key=lambda path: len(path.parts), reverse=True):
        _remove_empty(folder)
    if chosen:
        _remove_empty(plan.root)
    return outcome


def _reason(error):
    if isinstance(error, PermissionError):
        return "It is open in another program, or access was denied."
    if isinstance(error, OSError):
        return error.strerror or "It could not be deleted."
    return str(error)


def _delete(root, item):
    # Check every folder again. One could have become a link since the review.
    folder = item.path.parent
    while True:
        if not _plain(folder.lstat(), directory=True):
            raise ValueError("Its folder changed after you reviewed it, so it was kept.")
        if folder == root:
            break
        if root not in folder.parents:
            raise ValueError("It is outside Aether’s data folder, so it was kept.")
        folder = folder.parent
    info = item.path.lstat()
    if not _plain(info) or _identity(info) != item.identity:
        raise ValueError("It changed after you reviewed it, so it was kept.")
    item.path.unlink()


def _remove_empty(folder):
    try:
        if _plain(folder.lstat(), directory=True):
            folder.rmdir()
    except OSError:
        pass  # It still holds something that was kept.


def check_profiles(plan: Plan):
    """Refuse while another window has a profile open, including a source build."""
    from PySide6.QtCore import QLockFile

    for item in plan.group("profiles").items:
        if item.path.suffix != ".aether":
            continue
        lock = QLockFile(str(item.path.with_suffix(".lock")))
        lock.setStaleLockTime(0)
        if lock.tryLock(0):
            lock.unlock()
        elif lock.error() == QLockFile.LockError.LockFailedError:
            raise ValueError("A protected profile is still open in another Aether window.")


# Everything at the top of the Linux portable folder.
_PORTABLE = {
    "Aether",
    "Aether-Isolated",
    "aether.png",
    "README.md",
    "CHANGELOG.md",
    "SECURITY.md",
    "THIRD_PARTY.md",
    "companions",
    "docs",
    "notices",
}


def only_package(folder: Path) -> bool:
    """Whether a portable folder holds nothing but the package, so it can go as a whole.

    Someone may have unpacked it straight into a folder with their own files.
    """
    try:
        names = {path.name for path in _entries(folder)}
    except (OSError, ValueError):
        return False
    return "Aether" in names and names <= _PORTABLE and folder != Path.home()


def running() -> list[str]:
    """Names of other open copies of Aether, of either edition."""
    import psutil

    mine = {os.getpid()}
    try:
        current = psutil.Process()
        mine.update(p.pid for p in (*current.parents(), *current.children(recursive=True)))
    except psutil.Error:
        pass
    found = set()
    for process in psutil.process_iter(["exe"]):
        path = process.info["exe"]
        if not path or process.pid in mine:
            continue
        path = Path(path)
        if path.name.lower() not in ("aether", "aether.exe"):
            continue
        if path.parent.name == "MacOS":
            found.add(path.parents[2].stem)
        elif (path.parent / "_internal").is_dir():
            found.add(path.parents[1].name)
    return sorted(found)


def other_edition() -> bool:
    """Whether the other edition is installed where its package puts it."""
    if sys.platform == "win32":
        import winreg

        key = (
            "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\"
            f"local.aether.desktop.{OTHER}_is1"
        )
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as entry:
                folder = winreg.QueryValueEx(entry, "InstallLocation")[0]
            return (Path(folder) / "Aether" / "Aether.exe").is_file()
        except OSError:
            return False
    if sys.platform == "darwin":
        name = f"Aether {OTHER}.app"
        return any((base / name).is_dir() for base in _mac_folders())
    return Path(f"/opt/aether-{OTHER.lower()}/Aether/Aether").is_file()


def _mac_folders():
    return Path("/Applications"), Path.home() / "Applications"
