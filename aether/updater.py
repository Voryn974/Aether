"""Find, verify and hand over application updates.

Nothing here runs on its own. A check contacts GitHub only when the user asks,
or once a day at startup after they turn that on. A download starts only for a
manifest signed by a pinned key, and the installer starts only after Aether has
closed its workspace, once the file has been hashed again.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import http.client
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from . import RELEASE_VERSION, update_keys
from .edition import FULL
from .genio import tls_context
from .model_download import FileChanged, OperationCancelled, Partial, check_response
from .network_monitor import destination
from .settings_store import PrivateSettings
from .update_manifest import (
    MAX_ENVELOPE,
    UpdateError,
    manifest_name,
    notes_for,
    open_manifest,
    package_for,
    parse_version,
)

EDITION = "Full" if FULL else "Base"
DAY = 24 * 3600
_API = "api.github.com"
_SITE = "github.com"
# GitHub delivers release files from these hosts after one redirect.
_HOSTS = {
    _API,
    _SITE,
    "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
}
_MAX_LISTING = 8 << 20
_UNREACHABLE = "Could not reach GitHub securely. Check your connection and try again."


class UpdateSettings(PrivateSettings):
    """One device-wide choice, shared by both editions and every profile."""

    name = "updates.json"
    # "tried" limits automatic checks. "checked" is the last answer from GitHub.
    defaults = {"auto": False, "checked": 0, "tried": 0}
    max_bytes = 256

    def validate(self, payload):
        if (
            not isinstance(payload, dict)
            or set(payload) != {"auto", "checked", "tried"}
            or type(payload["auto"]) is not bool
            or any(
                type(payload[name]) is not int or not 0 <= payload[name] < 1 << 40
                for name in ("checked", "tried")
            )
        ):
            raise ValueError("Choose whether to check for updates.")
        return payload.copy()


# Network. Fixed HTTPS hosts, no credentials, and nothing about this device.


def _check_url(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc.lower() not in _HOSTS:
        raise UpdateError("GitHub redirected the update to an unexpected address.")


class _TLS(urllib.request.HTTPSHandler):
    def __init__(self, cancelled):
        super().__init__(context=tls_context())
        self.cancelled = cancelled

    def https_open(self, req):
        # Runs for every hop, so a lock also stops a redirect that is under way.
        if self.cancelled():
            raise OperationCancelled()
        _check_url(req.full_url)
        destination(urllib.parse.urlsplit(req.full_url).hostname, proxy=None)
        return super().https_open(req)


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, offset=0, cancelled=lambda: False):
    """Open one approved GitHub address. The same request is sent by every installation."""
    _check_url(url)
    # GitHub requires a user agent. Leave the version, edition and system out.
    request = urllib.request.Request(
        url, headers={"User-Agent": "Aether", "Accept-Encoding": "identity"}
    )
    if offset:
        request.add_header("Range", f"bytes={offset}-")
    try:
        opener = urllib.request.build_opener(_TLS(cancelled), _Redirect())
        return opener.open(request, timeout=20)
    except UpdateError:
        raise
    except urllib.error.HTTPError as error:
        error.close()
        if error.code in (403, 429):
            raise UpdateError("GitHub is limiting requests. Try again in an hour.") from None
        raise UpdateError(f"GitHub returned HTTP {error.code}. Try again later.") from None
    except (OSError, http.client.HTTPException, ValueError):
        raise UpdateError(_UNREACHABLE) from None


def _read(response, limit, cancelled):
    data = bytearray()
    try:
        while block := response.read(64 * 1024):
            data += block
            if cancelled():
                raise OperationCancelled()
            if len(data) > limit:
                raise UpdateError("GitHub returned more data than expected.")
    except (OSError, http.client.HTTPException):
        raise UpdateError(_UNREACHABLE) from None
    return bytes(data)


# Installation types


@dataclass(frozen=True)
class Target:
    """How this copy was installed. An unknown layout can check but never install."""

    kind: str = ""
    root: Path | None = None


def detect(*, executable=None, frozen=None, system=None, machine=None, dpkg=None) -> Target:
    if not (getattr(sys, "frozen", False) if frozen is None else frozen):
        return Target()
    system = system or sys.platform
    machine = (machine or platform.machine()).lower()
    executable = Path(executable or sys.executable).resolve()
    if system == "darwin":
        return Target("macos") if executable.parent.name == "MacOS" else Target()
    if executable.parent.name != "Aether" or len(executable.parents) < 3:
        return Target()
    root = executable.parents[1]
    if system == "win32":
        # Only our per-user Setup leaves an uninstaller beside this folder.
        return Target("windows", root) if (root / "unins000.exe").is_file() else Target()
    if system != "linux" or machine != "x86_64":
        return Target()
    package = "aether-" + EDITION.lower()
    listing = (dpkg or Path("/var/lib/dpkg/info")) / (package + ".list")
    if root == Path("/opt") / package:
        return Target("deb", root) if listing.is_file() else Target()
    if (root / "Aether-Isolated").is_file() and os.access(root.parent, os.W_OK):
        return Target("portable", root)
    return Target()


def _other_copies():
    """Other windows of this same installation. Setup would have to close them."""
    import psutil

    mine = {os.getpid()}
    with contextlib.suppress(psutil.Error):
        current = psutil.Process()
        mine.update(p.pid for p in (*current.parents(), *current.children(recursive=True)))
    count = 0
    wanted = os.path.normcase(os.path.realpath(sys.executable))
    for process in psutil.process_iter(["exe"]):
        path = process.info["exe"]
        if path and process.pid not in mine:
            count += os.path.normcase(os.path.realpath(path)) == wanted
    return count


def _digest(path, cancelled=lambda: False):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(4 << 20):
            if cancelled():
                raise OperationCancelled()
            digest.update(block)
    return digest.hexdigest()


@dataclass(frozen=True)
class Handoff:
    """One verified action to run after the workspace has closed."""

    command: tuple[str, ...]
    package: Path | None = None
    sha256: str = ""


def windows_command(setup: Path, root: Path, pid: int, *, reopen=True) -> tuple[str, ...]:
    # Setup shows its own progress and any error. It waits for this process to
    # exit, keeps the installed folder and never restarts the computer.
    return (
        str(setup),
        "/SILENT",
        "/SP-",
        "/NORESTART",
        "/CURRENTUSER",
        f"/DIR={root}",
        f"/LOG={setup.parent / 'setup.log'}",
        f"/AETHERPID={pid}",
        *(("/AETHEROPEN=1",) if reopen else ()),
    )


def quarantine(path: Path):
    """Mark the image as downloaded so macOS applies its usual checks to it."""
    subprocess.run(
        [
            "/usr/bin/xattr",
            "-w",
            "com.apple.quarantine",
            f"0081;{int(time.time()):x};Aether;",
            str(path),
        ],
        check=True,
        timeout=30,
    )


def unpack_portable(package, sha256, root, edition, label, report, cancelled) -> Path:
    """Unpack beside the running copy. The old folder stays untouched as a fallback."""
    destination_ = root.parent / f"Aether-{edition}-{label}-Linux-x86_64"
    digest = _unpacked.get(destination_)
    if digest and digest == sha256 and os.access(destination_ / "Aether/Aether", os.X_OK):
        # An earlier attempt was stopped or refused after unpacking. Finish it.
        return destination_
    if os.path.lexists(destination_):
        raise UpdateError(
            f"This version is already unpacked in {destination_.name}. "
            "Open it from there, or remove that folder and try again."
        )
    # A forced exit can leave this folder behind. It never has a usable name.
    with tempfile.TemporaryDirectory(
        prefix=".aether-update-", dir=root.parent, ignore_cleanup_errors=True
    ) as temporary:
        staging = Path(temporary)
        read = 0
        with tarfile.open(package, "r:xz") as archive:
            for member in archive:
                if cancelled():
                    raise OperationCancelled()
                archive.extract(member, staging, filter="data")
                read += 1
                if not read % 50:
                    report(0.5, f"Unpacking the new version · {read} files")
        folders = list(staging.iterdir())
        prefix = f"Aether-{edition}-{label.partition('-')[0]}-"
        if (
            len(folders) != 1
            or not folders[0].name.startswith(prefix)
            or not os.access(folders[0] / "Aether/Aether", os.X_OK)
        ):
            raise UpdateError("The update has an unexpected layout. Nothing was changed.")
        os.rename(folders[0], destination_)
        _unpacked[destination_] = sha256
    return destination_


def _child_environment():
    """Undo the packaged runtime's library paths before starting another program."""
    env = os.environ.copy()
    if getattr(sys, "frozen", False):
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if sys.platform == "linux":
            env.pop("LD_LIBRARY_PATH", None)
            if original:
                env["LD_LIBRARY_PATH"] = original
        if sys.platform == "win32":
            import ctypes

            ctypes.windll.kernel32.SetDllDirectoryW(None)
    return env


_approved: list[Handoff] = []
# Portable folders this process unpacked from a verified package but has not opened.
_unpacked: dict[Path, str] = {}


def finish():
    """Called once, after the desktop and its workspace have closed."""
    if not _approved:
        return
    handoff = _approved.pop()
    if handoff.package and _digest(handoff.package) != handoff.sha256:
        raise RuntimeError("The downloaded update changed. It was not installed.")
    launch(handoff.command)


def launch(command):
    """Start another program that outlives this one, without the packaged library paths."""
    options = {"start_new_session": True} if os.name == "posix" else {}
    subprocess.Popen(
        command,
        env=_child_environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=str(Path.home()),
        **options,
    )


def open_uninstaller():
    """Show the uninstaller once the workspace has closed. It asks before removing anything."""
    _approved[:] = [Handoff((sys.executable, "--uninstall"))]


@dataclass
class Found:
    label: str
    signed: bool
    package: dict | None = None
    notes: list = field(default_factory=list)


class Updater:
    """One workspace's view of updates. Downloads belong to the device and edition.

    Tests supply `keys`, `opener` and `target` directly. A shipped build reads
    none of them from the environment, the command line or a file.
    """

    def __init__(self, data_root, *, keys=None, opener=fetch, target=None, version=RELEASE_VERSION):
        self.settings = UpdateSettings(data_root)
        self.folder = Path(data_root).absolute() / "updates" / EDITION if data_root else None
        self.keys = update_keys.PUBLIC_KEYS if keys is None else keys
        self.opener = opener
        self.target = detect() if target is None else target
        self.version = version
        self.current = parse_version(version)
        self.found = None
        self.handoff = None
        self._lock = threading.Lock()
        self._saving = threading.Lock()
        self._forget_installed()

    # Local state

    def _files(self):
        try:
            return [p for p in self.folder.iterdir() if p.is_file() and not p.is_symlink()]
        except (OSError, AttributeError):
            return []

    def _forget_installed(self):
        """After an update, remove the installer that produced this version."""
        for path in self._files():
            label = path.name.removeprefix(f"Aether-{EDITION}-")
            for mark in ("-Windows-", "-macOS-", "-Linux-"):
                label = label.partition(mark)[0]
            version = parse_version(label)
            if version and version <= self.current:
                with contextlib.suppress(OSError):
                    path.unlink()

    def _partial(self):
        return Partial(self.folder, self.found.package["sha256"])

    def _ready(self):
        """A file only receives its final name after its hash has been verified."""
        package = self.found and self.found.package
        if not package or not self.folder:
            return False
        try:
            path = self.folder / package["name"]
            return path.is_file() and path.stat().st_size == package["size"]
        except OSError:
            return False

    def state(self):
        saved = self.settings.read()
        result = {
            "version": self.version,
            "kind": self.target.kind,
            "auto": saved["auto"],
            "checked": saved["checked"],
            "trusted": bool(self.keys),
            "page": f"https://{_SITE}/{update_keys.REPOSITORY}/releases",
            "found": None,
        }
        found = self.found
        if found:
            received = 0
            if found.package and not self._ready():
                with contextlib.suppress(ValueError, OSError):
                    received = self._partial().received()
            result["found"] = {
                "version": found.label,
                "signed": found.signed,
                "notes": found.notes,
                "size": found.package["size"] if found.package else 0,
                "file": found.package["name"] if found.package else "",
                "received": received,
                "ready": self._ready(),
            }
        return result

    def set_auto(self, enabled: bool):
        self._save(auto=enabled)

    def _save(self, **changes):
        with self._saving:
            self.settings.save({**self.settings.read(), **changes})

    def _open(self, url, cancelled, offset=0):
        """Never start a request after a stop, a lock or the end of the session."""
        if cancelled():
            raise OperationCancelled()
        return self.opener(url, offset, cancelled)

    def due(self):
        saved = self.settings.read()
        # A clock set back must not postpone checks forever.
        return saved["auto"] and not 0 <= time.time() - saved["tried"] < DAY

    # Remote work, always on a cancellable worker

    def check(self, report, cancelled):
        report(0, "Asking GitHub for the latest version…")
        if cancelled():
            raise OperationCancelled()
        # Count the attempt first, so a failing answer is not asked for again
        # each time Aether opens. Without this record the daily limit is lost.
        self._save(tried=int(time.time()))
        with self._open(
            f"https://{_API}/repos/{update_keys.REPOSITORY}/releases?per_page=20", cancelled
        ) as response:
            listing = _read(response, _MAX_LISTING, cancelled)
        try:
            releases = json.loads(listing)
            if not isinstance(releases, list):
                raise ValueError
        except (ValueError, RecursionError):
            raise UpdateError("GitHub returned an unexpected answer. Try again later.") from None
        self._save(checked=int(time.time()))
        best = None
        for release in releases:
            if not isinstance(release, dict) or release.get("draft") is not False:
                continue
            tag = release.get("tag_name")
            version = parse_version(tag[1:]) if isinstance(tag, str) and tag[:1] == "v" else None
            candidate = bool(version) and version[3] != 10000
            if (
                version is None
                or release.get("prerelease") is not candidate
                or version <= self.current
                # A stable installation is never moved to a test version.
                or (candidate and self.current[3] == 10000)
            ):
                continue
            if best is None or version > best[0]:
                best = version, tag[1:], release.get("assets")
        if best is None:
            with self._lock:
                self.found = None
                self._clear_except(None)
            return {"available": False}
        _, label, assets = best
        found = Found(label, False)
        names = {a.get("name") for a in assets or [] if isinstance(a, dict)}
        if self.keys and manifest_name(label) in names:
            report(0.5, "Verifying the signed release details…")
            with self._open(self._asset(label, manifest_name(label)), cancelled) as response:
                envelope = _read(response, MAX_ENVELOPE, cancelled)
            manifest = open_manifest(envelope, self.keys, label)
            found = Found(label, True, notes=notes_for(manifest, EDITION))
            if self.target.kind:
                found.package = package_for(manifest, EDITION, self.target.kind)
        if cancelled():
            raise OperationCancelled()
        with self._lock:
            self.found = found
            self._clear_except(found.package)
        return {"available": True}

    @staticmethod
    def _asset(label, name):
        return f"https://{_SITE}/{update_keys.REPOSITORY}/releases/download/v{label}/{name}"

    def _clear_except(self, package):
        """Drop superseded downloads. A file locked by another window stays."""
        keep = {package["name"], package["sha256"] + ".part"} if package else set()
        for path in self._files():
            if path.name in keep:
                continue
            with contextlib.suppress(OSError, ValueError):
                if path.suffix == ".part":
                    partial = Partial(self.folder, path.stem)
                    partial.discard(partial.received())
                elif path.name.startswith("Aether-"):
                    path.unlink()

    def package(self, version):
        """The reviewed package, or an error if a newer check replaced it."""
        found = self.found
        if not found or not found.package or found.label != version:
            raise UpdateError("Check for updates again before continuing.")
        return found.package

    def download(self, package, report, cancelled):
        try:
            self._download(package, report, cancelled)
        except OSError as error:
            if error.errno in (errno.ENOSPC, errno.EDQUOT) or getattr(error, "winerror", 0) == 112:
                raise UpdateError(
                    "The disk is full. Free some space, then resume the download."
                ) from None
            raise UpdateError("Could not save the update. Check the disk and try again.") from None
        return {"ready": True}

    def _download(self, package, report, cancelled):
        name, size, digest = package["name"], package["size"], package["sha256"]
        for folder in (self.folder.parent, self.folder):
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        final = self.folder / name
        try:
            partial = Partial(self.folder, digest)
        except ValueError:
            raise UpdateError(
                "Aether's data folder is on a network drive or behind a linked folder, so "
                "updates can't be downloaded here. Get the new version from GitHub instead."
            ) from None
        if final.exists():
            report(0, "Verifying the saved download…")
            if final.stat().st_size == size and _digest(final, cancelled) == digest:
                return
            final.unlink()
        try:
            offset = partial.received()
        except ValueError as error:
            raise UpdateError("The saved download changed. Discard it and try again.") from error
        # Setup and the portable copy both need room to unpack the package.
        needed = size - offset + (4 * size if self.target.kind in ("windows", "portable") else 0)
        if shutil.disk_usage(self.folder).free < needed:
            raise UpdateError(
                f"Not enough free space. This update needs about {needed / 1024**3:.1f} GiB."
            )
        if offset > size:
            partial.discard(offset)
            offset = 0
        self._receive(package, partial, offset, report, cancelled)
        os.replace(partial.data, final)

    def _receive(self, package, partial, offset, report, cancelled):
        size = package["size"]
        try:
            with partial.writer(offset, size) as stream:
                if offset < size:
                    url = self._asset(package["version"], package["name"])
                    with self._open(url, cancelled, offset) as response:
                        self._copy(response, stream, offset, size, report, cancelled)
                report(0.99, "Verifying the complete file…")
                try:
                    partial.verify(stream, size, package["sha256"], cancelled)
                except FileChanged:
                    raise UpdateError(
                        "The download changed while Aether was checking it, so it was "
                        "discarded. Nothing was installed. Try again."
                    ) from None
                except ValueError:
                    raise UpdateError(
                        "The download does not match the signed release and was discarded. "
                        "Nothing was installed."
                    ) from None
        except (UpdateError, OperationCancelled):
            raise
        except ValueError:
            raise UpdateError(
                "Another Aether window may be downloading this update. Close it and try again."
            ) from None

    @staticmethod
    def _copy(response, stream, offset, size, report, cancelled):
        try:
            check_response(response, offset, size)
        except ValueError:
            raise UpdateError(
                "GitHub could not continue this download. Discard it to start again."
                if offset
                else "GitHub returned an unexpected file. Try again later."
            ) from None
        received = offset
        while received < size:
            if cancelled():
                raise OperationCancelled()
            try:
                block = response.read(min(1 << 20, size - received))
            except (OSError, http.client.HTTPException):
                block = b""
            if not block:
                raise UpdateError("The connection was interrupted. Resume to continue.")
            stream.write(block)
            received += len(block)
            report(
                0.98 * received / size,
                f"{received / 1048576:.0f} of {size / 1048576:.0f} MiB received",
            )
        if response.read(1):
            raise UpdateError("GitHub returned more data than the signed release allows.")

    def discard(self):
        with self._lock:
            self.handoff = None
            self._clear_except(None)
        if self.found and self.found.package and (self._ready() or self._partial().received()):
            raise UpdateError("Another Aether window is using this download.")

    def prepare(self, package, report, cancelled):
        """Verify again and get ready. Only commit() lets the installer run."""
        self.handoff = None
        path = self.folder / package["name"]
        report(0, "Verifying the update…")
        if not path.is_file() or _digest(path, cancelled) != package["sha256"]:
            with contextlib.suppress(OSError):
                path.unlink()
            raise UpdateError("The saved update changed and was discarded. Download it again.")
        kind, root = self.target.kind, self.target.root
        if kind == "deb":
            # Installing system packages needs an administrator. Leave that to
            # the user's own terminal instead of asking for root from Aether.
            return {"command": "sudo apt install " + shlex.quote(str(path)), "quit": False}
        if kind in ("windows", "macos") and _other_copies():
            raise UpdateError("Close the other Aether windows first, then try again.")
        if kind == "windows":
            handoff = Handoff(
                windows_command(path, root, os.getpid(), reopen=len(sys.argv) < 2),
                path,
                package["sha256"],
            )
        elif kind == "macos":
            try:
                quarantine(path)
            except (OSError, subprocess.SubprocessError):
                raise UpdateError("macOS could not prepare the disk image. Try again.") from None
            handoff = Handoff(("/usr/bin/open", str(path)), path, package["sha256"])
        elif kind == "portable":
            try:
                folder = unpack_portable(
                    path, package["sha256"], root, EDITION, package["version"], report, cancelled
                )
            except (OSError, tarfile.TarError) as error:
                raise UpdateError(
                    "The disk is full. Free some space and try again."
                    if getattr(error, "errno", 0) in (errno.ENOSPC, errno.EDQUOT)
                    else "Could not unpack the update beside this copy. Nothing was changed."
                ) from None
            handoff = Handoff((str(folder / "Aether/Aether"), *sys.argv[1:]))
        else:
            raise UpdateError("Update this copy the way you installed it.")
        if cancelled():
            raise OperationCancelled()
        self.handoff = handoff
        return {"quit": True, "folder": folder.name if kind == "portable" else ""}

    def commit(self):
        """Start the prepared installer once Aether closes. An ordinary quit never does."""
        if self.handoff is None:
            raise UpdateError("Review the update again before installing.")
        _approved[:] = [self.handoff]
        self.handoff = None
