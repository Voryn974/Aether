"""The compact view owns one native window and never inspects global key state."""

import ctypes
import json
import unittest
from ctypes import wintypes
from unittest.mock import Mock, patch

try:
    from PySide6.QtCore import QRect, QSize, Qt
    from PySide6.QtWidgets import QApplication, QWidget

    from aether import quick_window as qw
    from aether.native_glass import frame_for
except ModuleNotFoundError as exc:
    if exc.name != "PySide6":
        raise
    raise unittest.SkipTest("Install Qt for compact-window checks.") from exc


class QuickWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication(["Aether test", "-platform", "offscreen"])

    def setUp(self):
        self.view = QWidget()
        self.view.setMinimumSize(720, 580)
        self.view.resize(774, 643)
        self.quick = qw.QuickWindow(self.view)
        self.addCleanup(self.view.close)
        self.addCleanup(self.quick.dismiss)

    def request(self, action, revision=0, **extra):
        body = {"action": action, "revision": revision, **extra}
        return json.loads(self.quick.reply(json.dumps(body).encode()))

    def test_position_is_clamped_to_the_selected_display(self):
        area = QRect(-1920, 0, 1920, 1080)
        previous = QRect(900, 1400, 540, 520)
        self.assertTrue(area.contains(qw._placement(area, previous)))
        self.assertTrue(area.contains(qw._placement(area, None)))

    def test_restore_and_lock_preserve_desktop_preferences(self):
        self.view.show()
        self.qt.processEvents()
        original = self.view.size()
        self.assertTrue(self.request("compact")["compact"])
        self.qt.processEvents()
        self.assertTrue(self.view.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        self.assertLess(self.view.width(), 500)
        self.view.resize(480, 405)
        self.assertFalse(self.request("restore")["compact"])
        self.assertFalse(self.view.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        self.assertEqual(self.view.minimumSize(), QSize(720, 580))
        self.assertEqual(self.view.size(), original)
        self.request("compact")
        self.assertEqual(self.view.size(), QSize(480, 405))
        self.quick.dismiss()
        self.assertEqual(self.view.size(), original)
        self.assertIn("error", self.request("compact"))
        self.assertIn("error", self.request("register", confirm=True))
        self.assertTrue(self.request("compact", revision=1)["compact"])
        self.assertNotEqual(self.view.size(), QSize(480, 405))

    def test_custom_platform_frame_and_maximized_state(self):
        with patch.object(QApplication, "platformName", return_value="windows"):
            frame = frame_for(self.view)
        self.frame = frame  # Keep the parent alive through the view's cleanup.
        self.addCleanup(frame.close)
        frame.showMaximized()
        self.qt.processEvents()
        self.assertTrue(self.request("compact")["compact"])
        self.qt.processEvents()
        self.assertTrue(frame.windowFlags() & Qt.WindowType.FramelessWindowHint)
        self.assertTrue(frame.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        self.assertLess(frame.width(), 540)
        self.quick.dismiss()
        self.assertTrue(frame.isMaximized())
        self.assertEqual(self.view.minimumSize(), QSize(720, 580))

    def test_only_fixed_actions_are_supported(self):
        self.assertEqual(
            json.loads(self.quick.reply(b'{"action":"status"}')),
            {"revision": 0, "globalAvailable": False, "registered": False, "compact": False},
        )
        for raw in (b"null", b"{" * 200, b"[]", b"\xff", b'{"action":"compact"}'):
            self.assertIn("error", json.loads(self.quick.reply(raw)))
        for action, extra in (
            ("register", {"confirm": True}),
            ("compact", {"position": [0, 0]}),
            ("restore", {"command": "exit"}),
            ("status", {}),
            ([], {}),
            ("dismiss", {"revision": False}),
            ("compact", {"revision": None}),
        ):
            with self.subTest(action=action, extra=extra):
                self.assertIn("error", self.request(action, **extra))

    def test_windows_registration_is_opt_in_and_released_before_queued_activation(self):
        self.quick._supported = True
        user = Mock()
        self.enterContext(patch.object(ctypes, "WinDLL", create=True, return_value=user))
        activate = self.enterContext(patch.object(self.quick, "_activate"))
        for approval in ({}, {"confirm": 1}, {"confirm": True, "key": 1}):
            self.assertIn("error", self.request("register", **approval))
        user.RegisterHotKey.assert_not_called()
        user.RegisterHotKey.return_value = False
        self.assertIn("could not reserve", self.request("register", confirm=True)["error"])
        user.RegisterHotKey.return_value = True
        self.assertTrue(self.request("register", confirm=True)["registered"])
        target = self.quick._shortcut
        self.assertIsNotNone(target)
        user.RegisterHotKey.assert_called_with(
            int(target.winId()), qw._HOTKEY_ID, qw._CTRL_SHIFT | qw._NO_REPEAT, qw._SPACE
        )
        msg = wintypes.MSG()
        msg.message = qw._WM_HOTKEY
        msg.wParam = qw._HOTKEY_ID
        target.nativeEvent(b"windows_generic_MSG", ctypes.addressof(msg))
        self.qt.processEvents()
        activate.assert_called_once()
        target.nativeEvent(b"windows_generic_MSG", ctypes.addressof(msg))
        self.quick.dismiss()
        self.qt.processEvents()
        user.UnregisterHotKey.assert_called_once_with(target._handle, qw._HOTKEY_ID)
        activate.assert_called_once()
        self.assertIsNone(self.quick._shortcut)
