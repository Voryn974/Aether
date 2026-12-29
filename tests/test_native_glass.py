"""Frame tests run without a desktop or any WebEngine profile."""

import unittest
from unittest.mock import Mock, patch

try:
    from PySide6.QtCore import QPoint, QRect, QSize, Qt
    from PySide6.QtWidgets import QApplication, QToolButton, QWidget

    from aether.native_glass import _drag_rect, configure_glass, frame_for
except ModuleNotFoundError as exc:
    if exc.name != "PySide6":
        raise
    raise unittest.SkipTest("Install the Qt dependencies for desktop frame tests.") from exc


class FrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication(["Aether test", "-platform", "offscreen"])

    def test_native_frame_preserves_alpha(self):
        view, page = QWidget(), Mock()
        configure_glass(view, page)
        self.assertTrue(view.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))
        self.assertEqual(page.setBackgroundColor.call_args.args[0].alpha(), 0)
        self.assertIs(frame_for(view), view)

    def test_move_and_resize(self):
        before = QRect(50, 40, 800, 725)
        minimum = QSize(720, 580)
        edge = Qt.Edge
        for edges, delta, expected in [
            (edge(0), QPoint(100, -10), before.translated(100, -10)),
            (edge.LeftEdge | edge.TopEdge, QPoint(500, 500), QRect(130, 185, 720, 580)),
            (edge.RightEdge | edge.BottomEdge, QPoint(-500, -500), QRect(50, 40, 720, 580)),
            (edge.RightEdge | edge.TopEdge, QPoint(10, -20), QRect(50, 20, 810, 745)),
            (edge.LeftEdge | edge.BottomEdge, QPoint(-15, 25), QRect(35, 40, 815, 750)),
        ]:
            with self.subTest(edges=edges):
                self.assertEqual(_drag_rect(before, edges, delta, minimum), expected)

    def test_platform_controls_and_hit_areas(self):
        for platform in ("windows", "cocoa"):
            with self.subTest(platform=platform):
                view = QWidget()
                view.setMinimumSize(400, 300)
                view.setWindowTitle("Aether")
                configure_glass(view, Mock())
                with patch.object(QApplication, "platformName", return_value=platform):
                    frame = frame_for(view)
                self.addCleanup(frame.close)
                frame.show()
                self.qt.processEvents()
                self.assertTrue(frame.windowFlags() & Qt.WindowType.FramelessWindowHint)
                self.assertEqual(frame.windowTitle(), "Aether")
                self.assertEqual(frame._edges(QPoint(1, 1)), Qt.Edge.LeftEdge | Qt.Edge.TopEdge)
                self.assertFalse(frame._edges(view.geometry().center()))
                image = frame.grab().toImage()
                center = image.rect().center()
                self.assertEqual(image.pixelColor(center).alpha(), int(platform == "windows"))
                self.assertEqual(image.pixelColor(center.x(), 12).alpha(), 255)
                buttons = {b.accessibleName(): b for b in frame.findChildren(QToolButton)}
                buttons["Maximize"].click()
                self.assertTrue(frame.isMaximized())
                self.assertEqual(buttons["Maximize"].accessibleName(), "Restore")
                buttons["Maximize"].click()
                self.assertFalse(frame.isMaximized())
                buttons["Minimize"].click()
                self.assertTrue(frame.isMinimized())
                frame.showNormal()
                buttons["Close"].click()
                self.assertFalse(frame.isVisible())
