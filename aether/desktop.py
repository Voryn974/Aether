"""Desktop UI. A private URL scheme connects bundled assets to the application.

No listening UI port, general-purpose JS/Python bridge, or browser profile.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QIcon
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
    QWebEngineUrlRequestInterceptor,
    QWebEngineUrlRequestJob,
    QWebEngineUrlScheme,
    QWebEngineUrlSchemeHandler,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel
from shiboken6 import isValid

from .appearance import MAX_APPEARANCE_BODY
from .chat_history import MAX_TURN_BODY
from .edition import FULL, NAME
from .image_inputs import MAX_SOURCE_BODY
from .native_glass import configure_glass, frame_for
from .profile_session import OPEN_ACTIONS, PICKER_ACTIONS, PROFILE_ACTIONS, ProfileSession
from .quick_window import QuickWindow
from .vault import write_note
from .voice import VoiceError
from .voice_session import VoiceSession

UI = Path(__file__).parent / "ui"
ASSETS = {
    "/": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/boot.js": ("boot.js", "text/javascript"),
    "/desktop-api.js": ("desktop-api.js", "text/javascript"),
    "/transcripts.js": ("transcripts.js", "text/javascript"),
    "/profiles.css": ("profiles.css", "text/css"),
    "/profiles.js": ("profiles.js", "text/javascript"),
    "/appearance.css": ("appearance.css", "text/css"),
    "/appearance.js": ("appearance.js", "text/javascript"),
    "/theme-model.js": ("theme-model.js", "text/javascript"),
    "/theme-controls.js": ("theme-controls.js", "text/javascript"),
    "/theme-presets.js": ("theme-presets.js", "text/javascript"),
    "/theme.css": ("theme.css", "text/css"),
    "/menu.js": ("menu.js", "text/javascript"),
    "/menu-plan.js": ("menu-plan.js", "text/javascript"),
    "/menu.css": ("menu.css", "text/css"),
    "/kit.js": ("kit.js", "text/javascript"),
    "/chat-models.js": ("chat-models.js", "text/javascript"),
    "/chat-context.js": ("chat-context.js", "text/javascript"),
    "/project-context.js": ("project-context.js", "text/javascript"),
    "/project-forms.js": ("project-forms.js", "text/javascript"),
    "/quick-search.js": ("quick-search.js", "text/javascript"),
    "/quick-layout.js": ("quick-layout.js", "text/javascript"),
    "/sharing.js": ("sharing.js", "text/javascript"),
    "/redact.js": ("redact.js", "text/javascript"),
    "/studio-raster.js": ("studio-raster.js", "text/javascript"),
    "/gallery.js": ("gallery.js", "text/javascript"),
    "/gallery.css": ("gallery.css", "text/css"),
    "/gallery-plan.js": ("gallery-plan.js", "text/javascript"),
    "/image-queue.js": ("image-queue.js", "text/javascript"),
    "/studio-queue.js": ("studio-queue.js", "text/javascript"),
    "/studio-queue.css": ("studio-queue.css", "text/css"),
    "/image-leases.js": ("image-leases.js", "text/javascript"),
    "/image-canvas.js": ("image-canvas.js", "text/javascript"),
    "/image-edit.js": ("image-edit.js", "text/javascript"),
    "/image-edit-plan.js": ("image-edit-plan.js", "text/javascript"),
    "/image-edit.css": ("image-edit.css", "text/css"),
    "/studio-source.js": ("studio-source.js", "text/javascript"),
    "/studio-families.js": ("studio-families.js", "text/javascript"),
    "/studio-presets.js": ("studio-presets.js", "text/javascript"),
    "/adapter-options.js": ("adapter-options.js", "text/javascript"),
    "/file-sets.js": ("file-sets.js", "text/javascript"),
    "/tip-plan.js": ("tip-plan.js", "text/javascript"),
    "/tip-topics.js": ("tip-topics.js", "text/javascript"),
    "/library-sets.js": ("library-sets.js", "text/javascript"),
    "/library-sets.css": ("library-sets.css", "text/css"),
    "/library-plan.js": ("library-plan.js", "text/javascript"),
    "/adapters.js": ("adapters.js", "text/javascript"),
    "/studio-device.js": ("studio-device.js", "text/javascript"),
    "/render-check.js": ("render-check.js", "text/javascript"),
    "/studio-plan.js": ("studio-plan.js", "text/javascript"),
    "/studio-controls.js": ("studio-controls.js", "text/javascript"),
    **{"/" + name: (name, "image/svg+xml") for name in ("aurora.svg", "dusk.svg", "silk.svg")},
    "/alpine.png": ("alpine.png", "image/png"),
    "/app.js": ("app.js", "text/javascript"),
    "/writing.js": ("writing.js", "text/javascript"),
    "/linked-actions.js": ("linked-actions.js", "text/javascript"),
    "/linked-plan.js": ("linked-plan.js", "text/javascript"),
    "/linked.css": ("linked.css", "text/css"),
    "/graph-layout.js": ("graph-layout.js", "text/javascript"),
    "/research-plan.js": ("research-plan.js", "text/javascript"),
    "/research-run.js": ("research-run.js", "text/javascript"),
    "/research-review.js": ("research-review.js", "text/javascript"),
    "/review-edits.js": ("review-edits.js", "text/javascript"),
    "/research-data.js": ("research-data.js", "text/javascript"),
    "/inbox-sources.js": ("inbox-sources.js", "text/javascript"),
    "/rounds.js": ("rounds.js", "text/javascript"),
    "/effort.js": ("effort.js", "text/javascript"),
    "/instructions.js": ("instructions.js", "text/javascript"),
    "/cloud-options.js": ("cloud-options.js", "text/javascript"),
    "/budget.js": ("budget.js", "text/javascript"),
    "/committee-cost.js": ("committee-cost.js", "text/javascript"),
    "/committee-plan.js": ("committee-plan.js", "text/javascript"),
    "/committee-review.js": ("committee-review.js", "text/javascript"),
    "/members.js": ("members.js", "text/javascript"),
    "/chat-limits.js": ("chat-limits.js", "text/javascript"),
    "/orb.js": ("orb.js", "text/javascript"),
    "/activity-log.js": ("activity-log.js", "text/javascript"),
    "/agent-tasks.js": ("agent-tasks.js", "text/javascript"),
    "/icons.js": ("icons.js", "text/javascript"),
    "/updates.js": ("updates.js", "text/javascript"),
    "/mark.svg": ("mark.svg", "image/svg+xml"),
    "/check.svg": ("check.svg", "image/svg+xml"),
    "/manrope.woff2": ("manrope.woff2", "font/woff2"),
}
for stem in (
    "quick-access",
    "privacy",
    "library-health",
    "studio",
    "projects",
    "project-transfer",
    "voice",
    "tips",
    "training",
    "agents",
    "activity",
    "usage",
    "committee",
    "inbox",
    "vault",
    "graph",
    "market",
    "desk",
    "paper",
    "research",
    "scenario",
):
    ASSETS[f"/{stem}.js"] = (f"{stem}.js", "text/javascript")
    ASSETS[f"/{stem}.css"] = (f"{stem}.css", "text/css")
if FULL:
    from .label_scan import MAX_LABEL_BODY

    for stem in ("label", "meals", "workouts", "planner", "insights", "journal"):
        ASSETS[f"/{stem}.css"] = (f"{stem}.css", "text/css")
    for stem in (
        "label",
        "schedule-parser",
        "dates",
        "daily-tips",
        "daily-plan",
        "daily-board",
        "calendar-conflicts",
        "progression",
        "planner",
        "planner-ai",
        "meals",
        "meal-data",
        "meal-week",
        "pantry-data",
        "pantry",
        "food",
        "calendar",
        "quick",
        "workouts",
        "insights",
        "health-transfer",
        "journal",
    ):
        ASSETS[f"/{stem}.js"] = (f"{stem}.js", "text/javascript")

MEDIA = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "audio/wav": "wav",
    "audio/mpeg": "mp3",
    "audio/flac": "flac",
    "video/mp4": "mp4",
    "video/webm": "webm",
}
MAX_BODY = 512 * 1024
START = QUrl("aether://app/")


def register():
    scheme = QWebEngineUrlScheme(b"aether")
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    flags = QWebEngineUrlScheme.Flag
    scheme.setFlags(flags.SecureScheme | flags.FetchApiAllowed | flags.CorsEnabled)
    QWebEngineUrlScheme.registerScheme(scheme)


def _local(url):
    return (
        url.scheme() == "aether"
        and url.authority() == "app"
        and not url.hasQuery()
        and not url.hasFragment()
    )


class Gate(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info):
        url = info.requestUrl()
        if not _local(url) and not url.toString().startswith("blob:aether://app/"):
            info.block(True)


class Page(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main):
        return main and url == START

    def javaScriptConsoleMessage(self, level, message, line, source):
        # Neither model content nor prompts go to application logs.
        pass


def call(app, action, body, chosen: Path | None = None, *, session=None):
    try:
        payload = json.loads(body.decode("utf-8"))
        if session is not None and action in PROFILE_ACTIONS:
            result = session.submit(action, payload, chosen)
        elif FULL and session is not None and action == "focus-timer":
            result = session.focus(app, payload)
        elif chosen is not None:
            # Paths enter only from our native picker, never from the renderer.
            if app.closed or not isinstance(payload, dict) or payload.get("confirm") is not True:
                raise ValueError("Confirm the selection in the native file picker first.")
            if action in ("project-transfer-save", "project-transfer-open"):
                result = app.project_transfers.handle(action, payload, chosen)
            elif action == "checkpoint-import":
                if set(payload) != {"confirm"}:
                    raise ValueError("Choose the checkpoint in the native file picker.")
                result = app.import_checkpoint(chosen)
            elif action == "image-import":
                if set(payload) != {"confirm", "category"} or payload["category"] not in (
                    "loras",
                    "vae",
                ):
                    raise ValueError("Choose a LoRA or VAE to import.")
                result = app.hub.import_image_component(chosen, payload["category"])
            elif action == "vault-connect":
                result = app.vault.connect(chosen)
            elif action == "vault-save":
                write_note(chosen, payload.get("text"))
                result = {"saved": True}
            else:
                raise ValueError("Unknown file action.")
        else:
            result = app.dispatch(action, payload)
        if action == "media":
            mime, data = result
            if mime not in MEDIA or not isinstance(data, bytes):
                raise ValueError("Unsupported output.")
            return mime, data
        return "application/json", json.dumps(result, allow_nan=False).encode()
    except (json.JSONDecodeError, UnicodeError, RecursionError):
        error = "Invalid request."
    except (ValueError, RuntimeError) as exc:
        error = str(exc)[:400]
    except Exception:
        error = "Request failed. Check your local setup."
    return "application/json", json.dumps({"error": error}).encode()


class Protocol(QWebEngineUrlSchemeHandler):
    completed = Signal(object, str, object, int)
    expired = Signal()
    profile_locked = Signal()
    picker_ready = Signal()

    def __init__(self, app, parent):
        super().__init__(parent)
        self.session = ProfileSession(app)
        self.last_activity = time.monotonic()
        self.completed.connect(self._deliver)
        self.slots = threading.BoundedSemaphore(8)
        self.picking = False
        self.voice = VoiceSession(self, parent.parent())

    @property
    def app(self):
        return self.session.app

    @Slot(object, str, object, int)
    def _deliver(self, request, mime, data, generation):
        # Queued completions may outlive a lock or a profile switch.
        if generation == self.session.generation:
            self.reply(request, mime, data)

    def reply(self, request, mime, data):
        if not isValid(request):
            return
        buf = QBuffer(request)
        buf.setData(data)
        buf.open(QIODevice.OpenModeFlag.ReadOnly)
        request.reply(mime.encode("ascii"), buf)

    def requestStarted(self, request):
        url, method = request.requestUrl(), bytes(request.requestMethod())
        if not _local(url):
            return request.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
        path = url.path()
        if method == b"GET" and path in ASSETS:
            name, mime = ASSETS[path]
            try:
                asset = (UI / name).read_bytes()
            except OSError:
                return request.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return self.reply(request, mime, asset)
        if (
            method != b"POST"
            or request.initiator().toString() != "aether://app"
            or not path.startswith("/api/")
        ):
            return request.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
        action = path[5:]
        # Picker commands must not open native dialogs over an active workspace.
        # ProfileSession also checks the lock on the worker after a file is chosen.
        if not self.session.locked and action in PICKER_ACTIONS:
            return self.reply(
                request, "application/json", b'{"error":"Lock the current workspace first."}'
            )
        if self.session.locked and action not in PICKER_ACTIONS | {
            "profile-state",
            "profile-ready",
        }:
            return self.reply(request, "application/json", b'{"error":"The workspace is locked."}')
        generation = self.session.generation
        app = self.app
        device = request.requestBody()
        if device is None or not device.open(QIODevice.OpenModeFlag.ReadOnly):
            return request.fail(QWebEngineUrlRequestJob.Error.RequestFailed)
        limit = MAX_APPEARANCE_BODY if path == "/api/appearance-save" else MAX_BODY
        if action == "chat-record":
            limit = MAX_TURN_BODY
        if path == "/api/voice":
            # Capture stays on the GUI thread. Cancellation must still work
            # when all background request slots are occupied.
            body = bytes(device.read(513))
            device.close()
            try:
                if self.app.closed or self.app.isolated:
                    self.voice.cancel()
                    raise VoiceError("The local voice server is unavailable in this session.")
                result = self.voice.handle(body)
            except VoiceError as exc:
                result = {"error": str(exc)}
            except Exception:
                self.voice.cancel()
                result = {"error": "Voice unavailable. Check your local setup."}
            return self.reply(request, "application/json", json.dumps(result).encode())
        if path == "/api/image-source":
            limit = MAX_SOURCE_BODY
        if FULL and path == "/api/label-scan":
            limit = MAX_LABEL_BODY
        body = bytes(device.read(limit + 1))
        device.close()
        if len(body) > limit:
            return self.reply(
                request, "application/json", b'{"error":"Too much data or too many requests."}'
            )
        if action in ("profile-lock", "profile-ready"):
            if action == "profile-ready" and self.session.locked:
                self.picker_ready.emit()
            if action == "profile-lock":
                try:
                    data = json.loads(body)
                    confirmed = isinstance(data, dict) and data.get("confirm") is True
                except (ValueError, RecursionError):
                    confirmed = False
                if not confirmed:
                    return self.reply(request, "application/json", b'{"error":"Confirm locking."}')
                if self.session.lock():
                    self.profile_locked.emit()
            return self.reply(request, "application/json", b"{}")
        if path in ("/api/update-quit", "/api/uninstall-quit"):
            # Close on the Qt thread. The installer or the uninstaller window
            # starts after the workspace has closed.
            try:
                if body != b'{"confirm":true}' or self.picking:
                    raise ValueError("Close the open file dialog first.")
                if path == "/api/update-quit":
                    self.app.commit_update()
                else:
                    self.app.commit_uninstall()
            except ValueError as exc:
                answer = json.dumps({"error": str(exc)}).encode()
                return self.reply(request, "application/json", answer)
            self.reply(request, "application/json", b"{}")
            QTimer.singleShot(0, QApplication.quit)
            return
        # Only active user interactions may extend a session. Job-status
        # polling, periodic market reads and vault syncs are not activity.
        if path == "/api/activity":
            self.maintain()
            if body == b"{}":
                self.last_activity = time.monotonic()
            return self.reply(request, "application/json", b"{}")
        if not self.slots.acquire(blocking=False):
            return self.reply(
                request, "application/json", b'{"error":"Too many requests. Try again."}'
            )
        if path == "/api/quick-window":
            self.slots.release()
            if self.app.closed or self.picking:
                return self.reply(request, "application/json", b'{"error":"Window unavailable."}')
            # A fixed set of desktop controls, handled only on the Qt thread.
            result = self.parent().parent().quick.reply(body)
            return self.reply(request, "application/json", result)
        chosen = None
        if path in (
            "/api/vault-connect",
            "/api/vault-save",
            "/api/image-import",
            "/api/checkpoint-import",
            "/api/profile-backup",
            "/api/profile-check-backup",
            "/api/profile-restore",
            "/api/project-transfer-save",
            "/api/project-transfer-open",
        ):
            if self.picking:
                self.slots.release()
                return self.reply(
                    request, "application/json", b'{"error":"Finish the open file dialog first."}'
                )
            self.picking = True
            try:
                if path in ("/api/image-import", "/api/checkpoint-import"):
                    selection, _ = QFileDialog.getOpenFileName(
                        self.parent().parent(),
                        "Choose a standalone SD checkpoint to copy"
                        if path == "/api/checkpoint-import"
                        else "Choose a local LoRA or VAE",
                        "",
                        "SafeTensors (*.safetensors)",
                        options=QFileDialog.Option.DontResolveSymlinks,
                    )
                elif action == "project-transfer-save":
                    selection, _ = QFileDialog.getSaveFileName(
                        self.parent().parent(),
                        "Save a new protected project transfer",
                        "Aether project.aetherproject",
                        "Aether project (*.aetherproject)",
                        options=QFileDialog.Option.DontConfirmOverwrite
                        | QFileDialog.Option.DontResolveSymlinks,
                    )
                elif action == "project-transfer-open":
                    selection, _ = QFileDialog.getOpenFileName(
                        self.parent().parent(),
                        "Open a protected project for review",
                        "",
                        "Aether project (*.aetherproject)",
                        options=QFileDialog.Option.DontResolveSymlinks,
                    )
                elif action == "profile-backup":
                    selection, _ = QFileDialog.getSaveFileName(
                        self.parent().parent(),
                        "Save an encrypted profile backup",
                        "Aether backup.aether",
                        "Aether backup (*.aether)",
                        options=QFileDialog.Option.DontConfirmOverwrite
                        | QFileDialog.Option.DontResolveSymlinks,
                    )
                elif action in ("profile-check-backup", "profile-restore"):
                    selection, _ = QFileDialog.getOpenFileName(
                        self.parent().parent(),
                        "Check a local Aether backup without restoring"
                        if action == "profile-check-backup"
                        else "Restore a local Aether profile into a new profile",
                        "",
                        "Aether backup (*.aether)",
                        options=QFileDialog.Option.DontResolveSymlinks,
                    )
                elif path == "/api/vault-connect":
                    selection = QFileDialog.getExistingDirectory(
                        self.parent().parent(),
                        "Choose a local Obsidian vault or notes folder",
                        "",
                        QFileDialog.Option.ShowDirsOnly | QFileDialog.Option.DontResolveSymlinks,
                    )
                else:
                    selection, _ = QFileDialog.getSaveFileName(
                        self.parent().parent(),
                        "Save a new Markdown note",
                        "Aether note.md",
                        "Markdown (*.md)",
                        options=QFileDialog.Option.DontConfirmOverwrite
                        | QFileDialog.Option.DontResolveSymlinks,
                    )
            except Exception:
                selection = ""
            finally:
                self.picking = False
            if not selection or not isValid(request):
                self.slots.release()
                return self.reply(request, "application/json", b'{"cancelled":true}')
            chosen = Path(selection)

        def execute():
            try:
                if generation != self.session.generation:
                    return
                answer = call(app, action, body, chosen, session=self.session)
                changed = self.session.generation != generation
                if changed and action in OPEN_ACTIONS and not self.session.locked:
                    self.last_activity = time.monotonic()
                elif changed:
                    return
                if isValid(self):
                    self.completed.emit(request, *answer, generation + int(changed))
            finally:
                self.slots.release()

        threading.Thread(target=execute, name="aether-api", daemon=True).start()

    def maintain(self):
        if self.session.locked:
            return
        if (
            self.app.profile_store is not None
            and time.monotonic() - self.last_activity >= self.session.options["minutes"] * 60
        ):
            if self.session.lock():
                self.profile_locked.emit()
            return
        self.app.expire(wait=False)
        if time.monotonic() - self.last_activity > 1800:
            self.last_activity = time.monotonic()
            self.voice.cancel()
            if self.app.reset_permissions():
                self.expired.emit()


class Window(QWebEngineView):
    def __init__(self, app):
        super().__init__()
        self.setWindowTitle(NAME)
        self.setMinimumSize(720, 580)
        area = self.screen().availableGeometry()
        self.resize(min(1380, int(area.width() * 0.92)), min(910, int(area.height() * 0.9)))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setAcceptDrops(False)
        self.profile = QWebEngineProfile(self)  # unnamed = off the record
        self.profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
        self.profile.setSpellCheckEnabled(False)
        self.profile.setPushServiceEnabled(False)
        self.gate = Gate(self.profile)
        self.profile.setUrlRequestInterceptor(self.gate)
        self.handler = Protocol(app, self.profile)
        self.cover = None
        self.handler.profile_locked.connect(self._lock_screen)
        self.handler.picker_ready.connect(self._picker_ready)
        self.profile.installUrlSchemeHandler(b"aether", self.handler)
        self.profile.downloadRequested.connect(self.save_media)
        page = Page(self.profile, self)
        page.loadStarted.connect(self.handler.voice.cancel)
        page.renderProcessTerminated.connect(self.handler.voice.cancel)
        configure_glass(self, page)
        self.setPage(page)
        self.quick = QuickWindow(self)
        self.loadStarted.connect(self.quick.dismiss)
        self.handler.expired.connect(
            lambda: page.runJavaScript("window.dispatchEvent(new Event('aether-expired'))")
        )
        attributes = QWebEngineSettings.WebAttribute
        for key in (
            "JavascriptCanOpenWindows",
            "LocalStorageEnabled",
            "LocalContentCanAccessRemoteUrls",
            "LocalContentCanAccessFileUrls",
            "HyperlinkAuditingEnabled",
            "PluginsEnabled",
            "ScreenCaptureEnabled",
            "WebGLEnabled",
            "JavascriptCanPaste",
            "DnsPrefetchEnabled",
            "PdfViewerEnabled",
            "NavigateOnDropEnabled",
            "BackForwardCacheEnabled",
        ):
            page.settings().setAttribute(getattr(attributes, key), False)
        page.permissionRequested.connect(lambda permission: permission.deny())
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.handler.maintain)
        self.timer.start(15000)
        self.load(START)

    def _lock_screen(self):
        self.handler.voice.cancel()
        self.quick.dismiss()
        if self.cover is None:
            self.cover = QLabel("Workspace locked", self)
            self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.cover.setAutoFillBackground(True)
            palette = self.cover.palette()
            palette.setColor(self.cover.backgroundRole(), Qt.GlobalColor.black)
            palette.setColor(self.cover.foregroundRole(), Qt.GlobalColor.white)
            self.cover.setPalette(palette)
        self.cover.setGeometry(self.rect())
        self.cover.show()
        self.cover.raise_()
        QTimer.singleShot(0, self.reload)

    def _picker_ready(self):
        if self.cover is not None:
            self.cover.hide()
            self.cover.deleteLater()
            self.cover = None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "cover", None) is not None:
            self.cover.setGeometry(self.rect())

    def closeEvent(self, event):
        self.handler.voice.cancel()
        self.quick.dismiss()
        self.handler.session.close()
        super().closeEvent(event)

    def hideEvent(self, event):
        self.handler.voice.cancel()
        super().hideEvent(event)

    def save_media(self, request):
        generation = self.handler.session.generation
        if self.handler.session.locked:
            request.cancel()
            return
        # Reviewed local exports have separate, fixed extensions. Never add
        # text or theme JSON to the media formats accepted from AI services.
        exports = {
            "text/plain": ("txt", "Save wildcard list", "Aether wildcards.txt", "Text"),
            "application/json": ("json", "Save theme", "Aether theme.json", "Theme"),
        }
        mime = request.mimeType()
        if mime in exports:
            ext, caption, filename, label = exports[mime]
        elif mime in MEDIA:
            ext = MEDIA[mime]
            caption, filename, label = "Save output", f"Aether.{ext}", "Media"
        else:
            request.cancel()
            return
        if not request.url().toString().startswith("blob:aether://app/"):
            request.cancel()
            return
        path, _ = QFileDialog.getSaveFileName(self, caption, filename, f"{label} (*.{ext})")
        if not isValid(request):
            return
        if (
            self.handler.session.locked
            or self.handler.session.generation != generation
            or not path
            or Path(path).suffix.lower() != "." + ext
        ):
            request.cancel()
            return
        request.setDownloadDirectory(str(Path(path).parent))
        request.setDownloadFileName(Path(path).name)
        request.accept()


def _mac_check_reporter(qt, frame):
    """Observe actual focus without forcing it in a hosted desktop session."""
    activated = False

    def observe(window):
        nonlocal activated
        if window is not None and window == frame.windowHandle():
            activated = True

    qt.focusWindowChanged.connect(observe)

    def report():
        if sys.stderr is not None:
            status = "observed" if activated or frame.isActiveWindow() else "not observed"
            print(
                f"macOS startup check · Qt style {qt.style().objectName()} · foreground activation {status}",
                file=sys.stderr,
                flush=True,
            )

    return report


def run(workspace, *, check=False):
    register()
    qt = QApplication(["Aether"])
    qt.setApplicationName(NAME)
    # The Cocoa frame, web view and native dialogs should all inherit the
    # bundled icon, including while the first key window is being activated.
    qt.setWindowIcon(QIcon(str(UI / "mark.svg")))
    window = Window(workspace)
    frame = frame_for(window)
    report_activation = None
    if check and sys.platform == "darwin":
        report_activation = _mac_check_reporter(qt, frame)
        if os.environ.get("AETHER_CHECK_INACTIVE") == "1":
            # Some hosted Mac sessions have no responsive IconServices agent when
            # AppKit requests a key window. Still show the real Cocoa web view.
            frame.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            frame.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus)
    frame.show()
    if check:
        # Verify required native dependencies as well as the desktop bridge.
        if not workspace.dispatch("changelog", {})["releases"]:
            raise RuntimeError("Bundled release notes are unavailable.")
        if FULL and getattr(sys, "frozen", False):
            from .label_scan import _recognize

            _recognize(bytes([255]) * (256 * 128), 256, 128)
        # Exercise the real bundled assets, scheme, permissions and hardware API.
        timer = QTimer(window)

        def probe():
            def finish(ready):
                if ready:
                    timer.stop()
                    if report_activation:
                        report_activation()
                    qt.exit(0)

            window.page().runJavaScript("document.documentElement?.dataset.ready === 'yes'", finish)

        timer.timeout.connect(probe)
        timer.start(250)
        QTimer.singleShot(45000, lambda: qt.exit(2))
    qt.aboutToQuit.connect(window.handler.session.close)
    qt.aboutToQuit.connect(window.page().deleteLater)
    return qt.exec()
