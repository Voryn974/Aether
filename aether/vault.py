"""In-memory Markdown index, new-note writer and confirmed, backed-up link appends."""

from __future__ import annotations

import os
import re
import secrets
import stat
import threading
import unicodedata
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote

from .model_files import change_time

_MAX_NOTES = 2000
_MAX_BYTES = 32 << 20
_MAX_FILE = 512 << 10
_MAX_ENTRIES = 50000
_MAX_DEPTH = 24
_MAX_LINKS = 96
_MAX_TAGS = 64
_MAX_ALIASES = 16
_LIMIT = "Some notes exceed the index limits. Choose a smaller folder for complete results."
_SKIPPED = "Some items were skipped because they were inaccessible, linked or not plain UTF-8 text."
_META_LIMIT = "Only the first 96 links, 64 tags and 16 aliases per note are indexed."
_FOLDER = "Select a local folder of notes, without shortcuts or linked folders."
_MISSING = "This note is no longer available. Refresh the vault."
_NEW_FILE = "Choose a new local .md filename in an existing folder."
_STALE = "A note changed or the preview expired. Refresh the vault and preview the link again."
_UNVERIFIED = "Could not verify the link. Check the source note and its backup before retrying."
_AMBIGUOUS = "The target has an ambiguous name. Choose a uniquely named note or folder."
_RESERVED = re.compile(r"(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³])", re.I)
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f-\x9f\ud800-\udfff\u202a-\u202e\u2066-\u2069]')
_UNAVAILABLE = (
    stat.FILE_ATTRIBUTE_REPARSE_POINT
    | stat.FILE_ATTRIBUTE_OFFLINE
    | stat.FILE_ATTRIBUTE_HIDDEN
    | stat.FILE_ATTRIBUTE_SYSTEM
    | 0x40000  # Windows recall on open
    | 0x400000  # Windows recall on data access
)


def _valid_name(name: str) -> bool:
    # Apply Windows filename rules everywhere so a saved note stays portable.
    return bool(
        name
        and not name.startswith(".")
        and not name.endswith((" ", "."))
        and not _UNSAFE.search(name)
        and not _RESERVED.fullmatch(name.split(".", 1)[0].rstrip())
    )


def _local(path: Path) -> bool:
    if (
        not isinstance(path, Path)
        or not path.is_absolute()
        or str(path).startswith(("//", "\\\\"))
        or not all(_valid_name(name) for name in path.parts[1:])
    ):
        return False
    if os.name == "nt":
        from ctypes import windll

        # Block mapped network drives as well as UNC and device paths.
        return windll.kernel32.GetDriveTypeW(path.anchor) in (2, 3, 6)
    return True


def _blocked(info, *, ancestor=False) -> bool:
    attributes = getattr(info, "st_file_attributes", 0)
    if ancestor:
        # A visible user-selected folder may have a hidden OS ancestor, e.g. AppData.
        attributes &= ~(stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM)
    return bool(
        stat.S_ISLNK(info.st_mode)
        or (attributes & _UNAVAILABLE)
        or (getattr(info, "st_flags", 0) & getattr(stat, "UF_HIDDEN", 0))
    )


def _identity(info):
    return info.st_dev, info.st_ino


class _Stamp(NamedTuple):
    identity: tuple[int, int]
    modified_ns: int
    changed_ns: int
    size: int


def _stamp(info) -> _Stamp:
    return _Stamp(_identity(info), info.st_mtime_ns, change_time(info), info.st_size)


def _stat(parent, name):
    if isinstance(parent, int):
        return os.stat(name, dir_fd=parent, follow_symlinks=False)
    return (parent / name).lstat()


def _file(parent, name, flags):
    if isinstance(parent, int):
        return os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=parent)
    return os.open(parent / name, flags | os.O_BINARY, 0o600)


def _single_file(info):
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not _blocked(info)


@contextmanager
def _directory(path: Path):
    """Reject links in each component. On POSIX anchor all I/O to open directories."""
    if os.name == "posix":
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        handle = os.open(path.anchor, flags)
        try:
            for part in path.parts[1:]:
                child = os.open(part, flags, dir_fd=handle)
                os.close(handle)
                handle = child
            info = os.fstat(handle)
            if _blocked(info):
                raise ValueError(_FOLDER)
            yield handle, info
        finally:
            os.close(handle)
    else:
        # Windows DirEntry may omit the link count and file identifier.
        folder = Path(path.anchor)
        for part in path.parts[1:]:
            folder /= part
            info = folder.lstat()
            if not stat.S_ISDIR(info.st_mode) or _blocked(info, ancestor=(folder != path)):
                raise ValueError(_FOLDER)
        yield folder, folder.lstat()


@contextmanager
def _child(parent, name, expected):
    if isinstance(parent, int):
        handle = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        try:
            if _identity(os.fstat(handle)) != _identity(expected):
                raise OSError
            yield handle
        finally:
            os.close(handle)
    else:
        with _directory(parent / name) as (folder, info):
            if _identity(info) != _identity(expected):
                raise OSError
            yield folder


def _read_text(parent, name, expected) -> str:
    with os.fdopen(_file(parent, name, os.O_RDONLY), "rb") as source:
        info = os.fstat(source.fileno())
        if not _single_file(info) or _stamp(info) != _stamp(expected):
            raise OSError
        body = source.read(_MAX_FILE + 1)
        if len(body) != info.st_size or _stamp(os.fstat(source.fileno())) != _stamp(info):
            raise OSError
    if b"\x00" in body:
        raise OSError
    return body.decode("utf-8-sig")


def write_note(path: Path, text: str) -> None:
    """Create exactly one new Markdown file at an explicitly chosen path."""
    if not _local(path) or path.suffix.lower() != ".md" or not path.stem.strip():
        raise ValueError(_NEW_FILE)
    if not isinstance(text, str) or not text.strip() or "\x00" in text or len(text) > _MAX_FILE:
        raise ValueError("Enter plain note text up to 512 KiB.")
    try:
        data = text.encode("utf-8")
        if len(data) > _MAX_FILE:
            raise ValueError("Shorten the note to 512 KiB.")
        with _directory(path.parent) as (parent, _):
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            with os.fdopen(_file(parent, path.name, flags), "wb") as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
    except FileExistsError:
        raise ValueError("A file already has this name. Choose a new name.") from None
    except (OSError, UnicodeError):
        raise ValueError("Could not save the note. Check the folder and free space.") from None


# Index only text. These patterns extract references, never markup to execute.
_FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})")
_FIELD = re.compile(r"^(tags?|alias(?:es)?):\s*(.*)$", re.I)
_TAG = re.compile(r"(?<![\w/#])#([\w][\w/-]{0,63})(?![\w/-])")
_REFERENCE = re.compile(
    r"(?<!\\)!?\[\[([^\]\n]{1,512})\]\]"
    r"|(?<![!\\])\[[^\]\n]{0,256}\]\(([^)\n]{1,512})\)"
    r"|(?:https?://|obsidian://|file:)\S+",
    re.I,
)


_MARKER = re.compile(r"(?<!\\)(?:\x60+|%%|<!--|-->|\$\$)")


def _prose(line: str, closing: str) -> tuple[str, str]:
    """Mask inline code, math and comments in place to retain exact offsets."""
    pieces = []
    start = 0
    for match in _MARKER.finditer(line):
        marker = match[0]
        if closing:
            if marker == closing:
                pieces.append(" " * (match.end() - start))
                start, closing = match.end(), ""
        elif marker != "-->":
            pieces.append(line[start : match.start()])
            start = match.start()
            closing = "-->" if marker == "<!--" else marker
    if closing:
        pieces.append(" " * (len(line) - start))
        # Inline code is line-local. Fenced code blocks are tracked separately.
        if closing.startswith("\x60"):
            closing = ""
    else:
        pieces.append(line[start:])
    return "".join(pieces), closing


def _key(value: str) -> str:
    return unicodedata.normalize("NFC", value).casefold()


def _frontmatter_end(lines):
    if lines and lines[0].strip() == "---":
        return next(
            (i for i in range(1, min(len(lines), 128)) if lines[i].strip() in ("---", "...")), -1
        )
    return -1


def _references(text: str, on_link=None):
    """Accept simple front matter, wiki links, inline Markdown links and hashtags."""
    aliases, tags, links = {}, {}, {}
    truncated = False

    def add(group, value, limit):
        nonlocal truncated
        if len(group) < limit:
            group[value] = None
        elif value not in group:
            truncated = True

    def mark(value):
        tag = value.removeprefix("#")
        if _TAG.fullmatch("#" + tag) and not tag.isdecimal():
            add(tags, _key(tag), _MAX_TAGS)

    def reference(match):
        wiki, markdown = match.groups()
        if wiki:
            target = wiki.split("|", 1)[0]
        elif markdown:
            target = re.split(r'\s+["\']', markdown, 1)[0].strip().strip("<>")
        else:
            return " "
        target = unquote(target.split("#", 1)[0].strip())
        if target and not target.startswith("/") and not any(c in target for c in ":\\?\x00"):
            ref = (bool(wiki), target)
            add(links, ref, _MAX_LINKS)
            if on_link and ref in links:
                on_link(line_offset + match.start(), line_offset + match.end(), ref)
        return " "

    fence = field = closing = ""
    lines = text.splitlines(keepends=True)
    header_end = _frontmatter_end(lines)
    offset = 0
    for i, chunk in enumerate(lines):
        line_offset, offset = offset, offset + len(chunk)
        line = chunk.rstrip("\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029")
        if i <= header_end:
            if i in (0, header_end):
                continue
            if match := _FIELD.match(line):
                field = match[1].lower()
                values = match[2].strip("[] ").split(",")
            elif field and line.lstrip().startswith("- "):
                values = [line.lstrip()[2:]]
            else:
                field = ""
                continue
            for value in values:
                value = value.strip().strip("'\"")
                if field.startswith("tag"):
                    mark(value)
                elif value and len(value) <= 180:
                    add(aliases, _key(value), _MAX_ALIASES)
            continue
        if fence:
            if line.strip().startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
            continue
        if not closing and (match := _FENCE.match(line)):
            fence = match[1]
            continue
        line, closing = _prose(line, closing)
        for tag in _TAG.findall(_REFERENCE.sub(reference, line)):
            mark(tag)
    return tuple(aliases), tuple(tags), tuple(links), truncated


@dataclass(frozen=True)
class _Note:
    id: str
    path: str
    stamp: _Stamp
    text: str
    aliases: tuple[str, ...]
    tags: tuple[str, ...]
    links: tuple[tuple[bool, str], ...]
    truncated: bool

    @property
    def title(self):
        return self.path.rsplit("/", 1)[-1][:-3]

    @property
    def folder(self):
        return self.path.rpartition("/")[0]

    @property
    def modified(self):
        return self.stamp.modified_ns / 1_000_000_000


def _wiki_link(target, notes):
    """Generate one inert, vault-relative destination from an indexed path only."""
    path = target.path[:-3]
    if (
        len(path) > 512
        or not path.isprintable()
        or re.search(r"[\[\]#^%|\x60{}]", path)
        or any(not _valid_name(p) or p != p.strip() for p in path.split("/"))
        or path.lower().endswith(".md")
    ):
        raise ValueError("This filename cannot be represented safely in a wiki link.")
    key = _key(path)
    for other in notes:
        if other.id == target.id:
            continue
        name = _key(other.path[:-3])
        if name == key or name.endswith("/" + key) or key in other.aliases:
            raise ValueError(_AMBIGUOUS)
    return f"[[{path}]]"


def _addition(source, markup, total_bytes):
    """Keep the entire original byte stream and use its line ending for new lines."""
    text = source.text
    ending = "\r\n" if "\r\n" in text else "\n"
    remaining = text.replace(ending, "")
    if "\r" in remaining or "\n" in remaining:
        raise ValueError("The note uses mixed or unsupported line endings.")
    lines = text.splitlines()
    if (
        (lines and lines[0].strip() == "---" and _frontmatter_end(lines) < 0)
        or text.rfind("<!--") > text.rfind("-->")
        or text.count("%%") % 2
        or text.count("$$") % 2
    ):
        raise ValueError("Close the note’s front matter, comment or math block before linking.")
    gap = ""
    if text and not text.endswith(ending * 2):
        gap = ending if text.endswith(ending) else ending * 2
    addition = gap + markup + ending
    data = addition.encode("utf-8")
    if source.stamp.size + len(data) > _MAX_FILE or total_bytes + len(data) > _MAX_BYTES:
        raise ValueError("Adding a link would exceed the note or vault size limit.")
    # Make sure the new link would be indexed, e.g. outside an unclosed code fence.
    _, _, links, truncated = _references(text + addition)
    if truncated or (True, markup[2:-2]) not in links:
        raise ValueError("Check for an open code block or too many references in the source note.")
    return data


def _lock_note(fd, write):
    """Locks are released by closing the descriptor. Never wait on another editor."""
    if os.name == "posix":
        import fcntl

        mode = fcntl.LOCK_EX if write else fcntl.LOCK_SH
        fcntl.flock(fd, mode | fcntl.LOCK_NB)
    else:
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK if write else msvcrt.LK_NBRLCK, _MAX_FILE + 1)


def _check_note(info, note):
    if not _single_file(info) or not info.st_ino or _stamp(info) != note.stamp:
        raise ValueError(_STALE)


def _current_bytes(root, stream, note):
    """Verify the open file, the directory entry and the exact indexed text."""
    _check_note(os.fstat(stream.fileno()), note)
    stream.seek(0)
    data = stream.read(_MAX_FILE + 1)
    if len(data) != note.stamp.size or data.decode("utf-8-sig") != note.text:
        raise ValueError(_STALE)
    # Reopen the path too. An anchored descriptor can outlive a moved folder.
    path = root / note.path
    with _directory(path.parent) as (folder, _):
        _check_note(_stat(folder, path.name), note)
    return data


@contextmanager
def _open_note(root, note, *, lock=False, for_append=False):
    path = root / note.path
    with _directory(path.parent) as (folder, _):
        info = _stat(folder, path.name)
        _check_note(info, note)
        if for_append and (info.st_mode & 0o7000 or not info.st_mode & 0o222):
            raise ValueError("Choose a writable source note with ordinary permissions.")
        write = for_append and lock  # Previews always keep read-only descriptors.
        flags = (os.O_RDWR | os.O_APPEND) if write else os.O_RDONLY
        with os.fdopen(
            _file(folder, path.name, flags), "r+b" if write else "rb", buffering=0
        ) as stream:
            if lock:
                _lock_note(stream.fileno(), write)
            data = _current_bytes(root, stream, note)
            yield folder, stream, data


def _backup(folder, name, data):
    """Keep the exclusive sibling backup even when a later append cannot be verified."""
    flags = os.O_RDWR | os.O_CREAT | os.O_EXCL
    try:
        with os.fdopen(_file(folder, name, flags), "r+b", buffering=0) as stream:
            if stream.write(data) != len(data):
                raise OSError
            os.fsync(stream.fileno())
            stream.seek(0)
            info = os.fstat(stream.fileno())
            if (
                not _single_file(info)
                or _identity(info) != _identity(_stat(folder, name))
                or stream.read(_MAX_FILE + 1) != data
            ):
                raise OSError
        if isinstance(folder, int):
            os.fsync(folder)
    except OSError:
        raise ValueError(
            "Could not create and verify a new backup. The note was left unchanged."
        ) from None


def _append_link(root, source, target, backup, data):
    attempted = False
    try:
        with (
            _open_note(root, source, lock=True, for_append=True) as (folder, stream, before),
            _open_note(root, target, lock=True) as (_, other, _),
        ):
            _backup(folder, backup, before)
            # Check for intervening edits during the backup.
            _current_bytes(root, other, target)
            _current_bytes(root, stream, source)
            # One append only. Never rewrite, truncate or automatically restore a live file.
            attempted = True
            if stream.write(data) != len(data):
                raise OSError
            os.fsync(stream.fileno())
            stream.seek(0)
            if stream.read(_MAX_FILE + 1) != before + data:
                raise OSError
    except OSError:
        if attempted:
            raise ValueError(_UNVERIFIED) from None
        raise


def _relative(folder: str, target: str) -> str:
    # Purely lexical. Link destinations never go to an OS file API.
    parts = folder.split("/") if folder else []
    for part in target.split("/"):
        if part == "..":
            if not parts:
                return ""
            parts.pop()
        elif part and part != ".":
            parts.append(part)
    return "/".join(parts)


def _lookup(notes: list[_Note]):
    paths, names = {}, {}

    def register(table, label, uid):
        key = _key(label)
        # Never guess between distinct notes with a shared name.
        if table.setdefault(key, uid) != uid:
            table[key] = None

    for note in notes:
        register(paths, note.path[:-3], note.id)
        register(names, note.title, note.id)
        for alias in note.aliases:
            register(names, alias, note.id)
    return paths, names


def _resolve(note, ref, lookup):
    """The graph and in-text buttons must resolve a given link identically."""
    paths, names = lookup
    wiki, raw = ref
    target = _key(raw).removesuffix(".md")
    local = _relative(_key(note.folder), target)
    linked = paths.get(local)
    if wiki and not target.startswith("."):
        if "/" in target:
            linked = paths.get(target) or linked
        else:
            linked = linked or names.get(target)
    return linked if linked != note.id else None


def _inline_links(note, lookup):
    # Only the open note gets ranges. JavaScript slices by UTF-16 code units,
    # so count each non-overlapping piece once, including any astral characters.
    spans = []
    cursor = units = 0

    def collect(start, end, ref):
        nonlocal cursor, units
        if len(spans) >= 256 or not (uid := _resolve(note, ref, lookup)):
            return
        position = units + len(note.text[cursor:start].encode("utf-16-le")) // 2
        units = position + len(note.text[start:end].encode("utf-16-le")) // 2
        spans.append({"start": position, "end": units, "id": uid})
        cursor = end

    if note.links:
        _references(note.text, collect)
    return spans


def _index(notes: list[_Note], lookup) -> list[dict]:
    by_id = {}
    for note in notes:
        by_id[note.id] = {
            "id": note.id,
            "title": note.title,
            "folder": note.folder,
            "modified": note.modified,
            "size": note.stamp.size,
            "tags": list(note.tags),
            "links": [],
            "backlinks": [],
        }
    for note in notes:
        links = by_id[note.id]["links"]
        for ref in note.links:
            linked = _resolve(note, ref, lookup)
            if linked and linked not in links:
                links.append(linked)
                by_id[linked]["backlinks"].append(note.id)
    return list(by_id.values())


class _Scan:
    """Build a fresh snapshot, retaining only unchanged file bodies and parsed links."""

    def __init__(self, device, prior):
        self.device = device
        self.prior = prior
        self.notes = {}
        self.warnings = set()
        self.visited = 0
        self.size = 0

    def walk(self, folder, prefix="", depth=0):
        # Bound enumeration even when a folder consists solely of non-note files.
        names = []
        with os.scandir(folder) as entries:
            for entry in entries:
                if self.visited >= _MAX_ENTRIES:
                    self.warnings.add(_LIMIT)
                    break
                self.visited += 1
                if _valid_name(entry.name):
                    names.append(entry.name)
        for name in sorted(names):
            if len(self.notes) >= _MAX_NOTES:
                self.warnings.add(_LIMIT)
                break
            path = prefix + name
            try:
                info = _stat(folder, name)
                if _blocked(info) or info.st_dev != self.device:
                    self.warnings.add(_SKIPPED)
                elif stat.S_ISDIR(info.st_mode):
                    if depth >= _MAX_DEPTH or self.visited >= _MAX_ENTRIES:
                        self.warnings.add(_LIMIT)
                        continue
                    with _child(folder, name, info) as child:
                        self.walk(child, path + "/", depth + 1)
                elif name.lower().endswith(".md"):
                    self.note(folder, name, path, info)
            except (OSError, ValueError):
                self.warnings.add(_SKIPPED)

    def note(self, folder, name, path, info):
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            self.warnings.add(_SKIPPED)
            return
        if info.st_size > _MAX_FILE or self.size + info.st_size > _MAX_BYTES:
            self.warnings.add(_LIMIT)
            return
        previous = self.prior.get(path)
        stamp = _stamp(info)
        if previous and previous.stamp == stamp:
            self.notes[path] = previous
        else:
            text = _read_text(folder, name, info)
            key = previous.id if previous else secrets.token_hex(16)
            self.notes[path] = _Note(key, path, stamp, text, *_references(text))
        if self.notes[path].truncated:
            self.warnings.add(_META_LIMIT)
        self.size += info.st_size


@dataclass(frozen=True)
class _Preview:
    version: str
    source: _Note
    target: _Note
    backup: str


class Vault:
    """One local directory per session. All public results are detached snapshots."""

    def __init__(self):
        self._lock = threading.Lock()
        self._root = self._root_id = None
        self._notes: dict[str, _Note] = {}
        self._by_id: dict[str, _Note] = {}
        self._pending: _Preview | None = None
        self._lookup = ({}, {})

    def _refresh(self, root, *, reconnect):
        previous = {} if reconnect else self._notes
        with _directory(root) as (folder, info):
            identity = _identity(info)
            if not reconnect and self._root_id != identity:
                raise ValueError(_FOLDER)
            scanner = _Scan(info.st_dev, previous)
            scanner.walk(folder)
        notes = sorted(scanner.notes.values(), key=lambda n: (_key(n.title), n.path))
        lookup = _lookup(notes)
        index = _index(notes, lookup)
        self._lookup = lookup
        self._root, self._root_id = root, identity
        self._notes = scanner.notes
        self._by_id = {note.id: note for note in notes}
        if reconnect:
            self._pending = None
        return {
            "connected": True,
            "name": root.name,
            "notes": index,
            "warnings": sorted(scanner.warnings),
        }

    def connect(self, root: Path) -> dict:
        if not _local(root) or root == root.parent:
            raise ValueError(_FOLDER)
        home = Path.home()
        if any(_key(str(root)) == _key(str(folder)) for folder in (home, *home.parents)):
            raise ValueError(
                "Choose a folder of notes inside your home directory or another local drive."
            )
        with self._lock:
            try:
                return self._refresh(root, reconnect=True)
            except (OSError, ValueError):
                raise ValueError(_FOLDER) from None

    def sync(self) -> dict:
        with self._lock:
            if not self._root:
                return self._clear()
            try:
                return self._refresh(self._root, reconnect=False)
            except (OSError, ValueError):
                result = self._clear()
                result["warnings"].append(
                    "The vault is unavailable or changed. Select the folder again."
                )
                return result

    def read(self, id: str, *, inline: bool = False) -> dict:
        with self._lock:
            if not isinstance(id, str) or id not in self._by_id:
                raise ValueError(_MISSING)
            note = self._by_id[id]
            result = {
                "id": note.id,
                "title": note.title,
                "text": note.text,
                "modified": note.modified,
            }
            if inline:
                result["spans"] = _inline_links(note, self._lookup)
            return result

    def _prepare_link(self, source, target):
        # Only unchanged notes retain object identity during a refresh.
        snapshot = self._refresh(self._root, reconnect=False)
        if self._by_id.get(source.id) is not source or self._by_id.get(target.id) is not target:
            raise ValueError(_STALE)
        if _LIMIT in snapshot["warnings"]:
            raise ValueError("The index is incomplete. Select a smaller vault before linking.")
        markup = _wiki_link(target, self._by_id.values())
        row = next(row for row in snapshot["notes"] if row["id"] == source.id)
        if target.id in row["links"]:
            return markup, b""
        total = sum(note.stamp.size for note in self._by_id.values())
        return markup, _addition(source, markup, total)

    def link_preview(self, source_id: str, target_id: str) -> dict:
        """Issue one session-bound proposal. No path or link text comes from the UI."""
        with self._lock:
            self._pending = None
            if any(
                not isinstance(uid, str) or uid not in self._by_id for uid in (source_id, target_id)
            ):
                raise ValueError(_MISSING)
            if source_id == target_id:
                raise ValueError("Choose two different notes to create a link.")
            source, target = self._by_id[source_id], self._by_id[target_id]
            try:
                markup, addition = self._prepare_link(source, target)
                with (
                    _open_note(self._root, source, for_append=bool(addition)),
                    _open_note(self._root, target),
                ):
                    version = secrets.token_hex(16)
                    backup = f".aether-{secrets.token_hex(12)}.bak" if addition else ""
            except (OSError, UnicodeError):
                raise ValueError(_STALE) from None
            if addition:
                self._pending = _Preview(version, source, target, backup)
            return {
                "source": source.id,
                "target": target.id,
                "sourceTitle": source.title,
                "targetTitle": target.title,
                "markup": markup,
                "version": version,
                "alreadyLinked": not addition,
                "backup": backup,
            }

    def add_link(self, source_id: str, target_id: str, version: str) -> dict:
        """Consume the last preview, append the confirmed link, then rebuild backlinks."""
        with self._lock:
            preview, self._pending = self._pending, None
            if (
                not preview
                or preview.version != version
                or preview.source.id != source_id
                or preview.target.id != target_id
            ):
                raise ValueError(_STALE)
            source, target = preview.source, preview.target
            try:
                _, addition = self._prepare_link(source, target)
                if not addition:
                    raise ValueError(_STALE)
                _append_link(self._root, source, target, preview.backup, addition)
            except (OSError, UnicodeError):
                raise ValueError(
                    "Could not lock or verify both notes. Close other editors and preview again."
                ) from None
            try:
                snapshot = self._refresh(self._root, reconnect=False)
                current = self._by_id.get(source.id)
                row = next((row for row in snapshot["notes"] if row["id"] == source.id), None)
                if (
                    not current
                    or current.stamp.identity != source.stamp.identity
                    or current.text != source.text + addition.decode("utf-8")
                    or self._by_id.get(target.id) is not target
                    or not row
                    or target.id not in row["links"]
                ):
                    raise ValueError(_UNVERIFIED)
                return snapshot
            except (OSError, ValueError):
                raise ValueError(_UNVERIFIED) from None

    def search(self, query: str) -> dict:
        if not isinstance(query, str) or len(query) > 256:
            raise ValueError("Use a search query up to 256 characters.")
        term = _key(query.strip())
        with self._lock:
            if not self._root:
                raise ValueError("Connect an Obsidian folder first.")
            if not term:
                return {"ids": list(self._by_id)}
            if term.startswith("#"):
                matches = [n.id for n in self._by_id.values() if term[1:] in n.tags]
            else:
                matches = [
                    n.id
                    for n in self._by_id.values()
                    if term in _key(n.path) or term in _key(n.text)
                ]
            return {"ids": matches}

    def _clear(self):
        self._pending = None
        self._root = self._root_id = None
        self._notes.clear()
        self._by_id.clear()
        self._lookup = ({}, {})
        return {"connected": False, "name": "", "notes": [], "warnings": []}

    def close(self) -> dict:
        with self._lock:
            return self._clear()
