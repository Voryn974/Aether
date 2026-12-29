"""A compact view of the original window and a session-only Windows shortcut."""

from __future__ import annotations

import json
import sys

from PySide6.QtCore import QRect, QSize, Qt, QTimer
from PySide6.QtWidgets import QApplication, QWidget

_MINI_SIZE = QSize(428, 570)
_MINI_MINIMUM = QSize(345, 365)
_HOTKEY_ID = 0x4151
_WM_HOTKEY = 0x0312
_CTRL_SHIFT = 0x0002 | 0x0004
_NO_REPEAT = 0x4000
_SPACE = 0x20


class _ShortcutWindow(QWidget):
    """A never-shown destination for a single OS-registered WM_HOTKEY.

    No keyboard hook, global event filter, keyboard state reads or polling.
    Keep this handle separate from the frame Qt recreates on flag changes.
    """

    def __init__(self, activate):
        super().__init__(None, Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.activate = activate
        self.registered = False

    def register(self):
        import ctypes
        from ctypes import wintypes

        user = ctypes.WinDLL("user32", use_last_error=True)
        register = user.RegisterHotKey
        register.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        register.restype = wintypes.BOOL
        self._unregister = user.UnregisterHotKey
        self._unregister.argtypes = [wintypes.HWND, ctypes.c_int]
        self._unregister.restype = wintypes.BOOL
        self._handle = int(self.winId())
        if not register(self._handle, _HOTKEY_ID, _CTRL_SHIFT | _NO_REPEAT, _SPACE):
            raise ValueError("Windows could not reserve Ctrl+Shift+Space. Try the in-app shortcut.")
        self.registered = True

    def release(self):
        if self.registered:
            self.registered = False
            self._unregister(self._handle, _HOTKEY_ID)
        self.deleteLater()

    def nativeEvent(self, event_type, message):
        if self.registered and bytes(event_type) == b"windows_generic_MSG":
            from ctypes import wintypes

            event = wintypes.MSG.from_address(int(message))
            if event.message == _WM_HOTKEY and event.wParam == _HOTKEY_ID:
                QTimer.singleShot(0, self._deliver)
                return True, 0
        return super().nativeEvent(event_type, message)

    def _deliver(self):
        if self.registered:
            self.activate()


def _placement(area: QRect, previous: QRect | None) -> QRect:
    """Keep a resized compact window on the current monitor."""
    size = previous.size() if previous else _MINI_SIZE
    size = size.boundedTo(area.size()).expandedTo(_MINI_MINIMUM)
    x = previous.x() if previous else area.right() - size.width() - 23
    y = previous.y() if previous else area.top() + 36
    x = max(area.left(), min(x, area.right() - size.width() + 1))
    y = max(area.top(), min(y, area.bottom() - size.height() + 1))
    return QRect(x, y, size.width(), size.height())


class QuickWindow:
    """Handle a fixed set of GUI-thread commands, never arbitrary geometry or input."""

    def __init__(self, view):
        self.view = view
        self._normal = None
        self._last = None
        self._shortcut = None
        self._revision = 0
        self._supported = sys.platform == "win32" and QApplication.platformName() == "windows"
        QApplication.instance().aboutToQuit.connect(self._release)
        view.destroyed.connect(self._release)

    def _activate(self):
        if self._shortcut and not QApplication.activeModalWidget():
            self.view.page().runJavaScript("window.dispatchEvent(new Event('aether-compact'))")

    def _release(self):
        if self._shortcut:
            self._shortcut.release()
            self._shortcut = None

    def _register(self):
        if not self._supported:
            raise ValueError("Use the in-app shortcut on this platform.")
        if self._shortcut:
            return
        target = _ShortcutWindow(self._activate)
        try:
            target.register()
        except Exception:
            target.release()
            raise
        self._shortcut = target

    def _compact(self):
        if self._normal:
            return
        frame = self.view.window()
        self._normal = (
            frame.saveGeometry(),
            frame.windowState() & ~Qt.WindowState.WindowMinimized,
            frame.minimumSize(),
            self.view.minimumSize(),
            bool(frame.windowFlags() & Qt.WindowType.WindowStaysOnTopHint),
        )
        area = frame.screen().availableGeometry()
        frame.setWindowState(Qt.WindowState.WindowNoState)
        self.view.setMinimumSize(_MINI_MINIMUM)
        frame.setMinimumSize(_MINI_MINIMUM)
        frame.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        frame.setGeometry(_placement(area, self._last))
        frame.show()
        frame.raise_()
        frame.activateWindow()

    def _restore(self, *, activate=True):
        if not self._normal:
            return
        frame = self.view.window()
        geometry, state, minimum, view_minimum, was_pinned = self._normal
        visible = frame.isVisible()
        if not (frame.isMaximized() or frame.isMinimized()):
            self._last = frame.geometry()
        if not activate and frame.isMinimized():
            state |= Qt.WindowState.WindowMinimized
        frame.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, was_pinned)
        self.view.setMinimumSize(view_minimum)
        frame.setMinimumSize(minimum)
        frame.restoreGeometry(geometry)
        frame.setWindowState(state)
        self._normal = None
        if visible or activate:
            frame.show()
        if activate:
            frame.raise_()
            frame.activateWindow()

    def dismiss(self):
        """Invalidate queued requests, release the shortcut and leave compact mode."""
        self._revision += 1
        self._release()
        self._restore(activate=False)
        self._last = None

    def _apply(self, payload):
        if payload == {"action": "status"}:
            return
        if (
            not isinstance(payload, dict)
            or type(payload.get("revision")) is not int
            or payload["revision"] != self._revision
        ):
            raise ValueError("These shortcuts belong to an earlier session.")
        action = payload.get("action")
        if action == "register":
            if set(payload) != {"action", "revision", "confirm"} or payload["confirm"] is not True:
                raise ValueError("Approve this Windows shortcut first.")
            self._register()
            return
        if set(payload) != {"action", "revision"}:
            raise ValueError("Unsupported shortcut settings.")
        if action == "unregister":
            self._release()
        elif action == "compact":
            self._compact()
        elif action == "restore":
            self._restore()
        elif action == "dismiss":
            self.dismiss()
        else:
            raise ValueError("Unsupported shortcut action.")

    def reply(self, body: bytes) -> bytes:
        try:
            if len(body) > 192:
                raise ValueError("Unsupported shortcut settings.")
            self._apply(json.loads(body.decode("utf8")))
            return json.dumps(
                {
                    "revision": self._revision,
                    "compact": bool(self._normal),
                    "globalAvailable": self._supported,
                    "registered": bool(self._shortcut),
                }
            ).encode()
        except (json.JSONDecodeError, UnicodeError):
            return b'{"error":"Invalid shortcut request."}'
        except ValueError as exc:
            return json.dumps({"error": str(exc)}).encode()
        except Exception:
            return b'{"error":"Cannot change the assistant window or shortcut."}'
