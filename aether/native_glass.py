"""Keep the web surface's alpha channel all the way to the desktop compositor.

Qt requires a frameless top-level window for per-pixel alpha on Windows and
macOS. Those platforms get real Qt window controls outside the web view. The
renderer never supplies window commands or receives desktop pixels.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRect, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


def configure_glass(view, page):
    """Configure before showing the widget. The page draws any opaque tint."""
    view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    page.setBackgroundColor(QColor(0, 0, 0, 0))


def frame_for(view):
    platform = QApplication.platformName()
    if platform in {"windows", "cocoa"}:
        return _Frame(view, platform)
    return view


def _drag_rect(start, edges, delta, minimum):
    """Fallback only for platforms where Qt cannot begin a native move or resize."""
    if not edges:
        return start.translated(delta)
    rect = QRect(start)
    if edges & Qt.Edge.LeftEdge:
        rect.setLeft(min(start.left() + delta.x(), start.right() - minimum.width() + 1))
    if edges & Qt.Edge.RightEdge:
        rect.setWidth(max(start.width() + delta.x(), minimum.width()))
    if edges & Qt.Edge.TopEdge:
        rect.setTop(min(start.top() + delta.y(), start.bottom() - minimum.height() + 1))
    if edges & Qt.Edge.BottomEdge:
        rect.setHeight(max(start.height() + delta.y(), minimum.height()))
    return rect


class _Frame(QWidget):
    _GRIP = 5

    def __init__(self, view, platform):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setWindowTitle(view.windowTitle())
        self.setWindowIcon(view.windowIcon())
        self._view = view
        self._drag = None
        self._windows = platform == "windows"
        layout = QVBoxLayout(self)
        layout.setSpacing(0)
        title = QHBoxLayout()
        title.setSpacing(0)
        layout.addLayout(title)
        layout.addWidget(view, 1)
        label = QLabel(view.windowTitle())
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        if self._windows:
            label.setIndent(8)
        else:
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        view.setCursor(Qt.CursorShape.ArrowCursor)

        def button(name, icon, fallback, action):
            btn = QToolButton(self)
            btn.setAutoRaise(True)
            btn.setCursor(Qt.CursorShape.ArrowCursor)
            btn.setFixedSize(40, 30)
            btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self._set_control(btn, name, icon, fallback)
            btn.clicked.connect(action)
            return btn

        icons = QStyle.StandardPixmap
        minimize = button("Minimize", icons.SP_TitleBarMinButton, "−", self.showMinimized)
        self._maximize = button("Maximize", icons.SP_TitleBarMaxButton, "□", self._toggle)
        close = button("Close", icons.SP_TitleBarCloseButton, "×", self.close)
        if self._windows:
            title.addWidget(label, 1)
            for btn in (minimize, self._maximize, close):
                title.addWidget(btn)
        else:
            for btn in (close, minimize, self._maximize):
                title.addWidget(btn)
            title.addWidget(label, 1)
            title.addSpacing(3 * close.width())
        self._state()
        self.resize(view.size().expandedTo(layout.minimumSize()))
        self.setFocusProxy(view)

    def _set_control(self, button, name, icon, fallback):
        button.setAccessibleName(name)
        button.setToolTip(name)
        button.setIcon(self.style().standardIcon(icon))
        mode = Qt.ToolButtonStyle
        button.setToolButtonStyle(
            mode.ToolButtonTextOnly if button.icon().isNull() else mode.ToolButtonIconOnly
        )
        button.setText(fallback)

    def _state(self):
        maximized = self.isMaximized() or self.isFullScreen()
        grip = 0 if maximized else self._GRIP
        self.layout().setContentsMargins(grip, grip, grip, grip)
        icons = QStyle.StandardPixmap
        if maximized:
            self._set_control(self._maximize, "Restore", icons.SP_TitleBarNormalButton, "▣")
        else:
            self._set_control(self._maximize, "Maximize", icons.SP_TitleBarMaxButton, "□")

    def _toggle(self):
        if self.isMaximized() or self.isFullScreen():
            self.showNormal()
        else:
            self.showMaximized()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._drag = None
            self._state()

    def paintEvent(self, event):
        painter = QPainter(self)
        # On Windows, completely clear pixels of layered windows let clicks
        # reach an unrelated app underneath. Use the minimum nonzero alpha.
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(self.rect(), QColor(0, 0, 0, int(self._windows)))
        grip = self.layout().contentsMargins().left()
        painter.fillRect(
            grip, grip, self._view.width(), self._view.y() - grip, self.palette().window()
        )
        if grip:
            painter.setPen(self.palette().mid().color())
            painter.drawRect(self.rect().adjusted(grip - 1, grip - 1, -grip, -grip))

    def _edges(self, pos):
        result = Qt.Edge(0)
        margin = self.layout().contentsMargins().left()
        if pos.x() < margin:
            result |= Qt.Edge.LeftEdge
        elif pos.x() >= self.width() - margin:
            result |= Qt.Edge.RightEdge
        if pos.y() < margin:
            result |= Qt.Edge.TopEdge
        elif pos.y() >= self.height() - margin:
            result |= Qt.Edge.BottomEdge
        return result

    def mousePressEvent(self, event):
        self._drag = None
        pos = event.position().toPoint()
        edges = self._edges(pos)
        if event.button() != Qt.MouseButton.LeftButton or (not edges and pos.y() >= self._view.y()):
            return super().mousePressEvent(event)
        handle = self.windowHandle()
        if edges:
            if handle.startSystemResize(edges):
                return
        elif handle.startSystemMove() or self.isMaximized() or self.isFullScreen():
            return
        self._drag = self.geometry(), edges, event.globalPosition().toPoint()

    def mouseMoveEvent(self, event):
        if self._drag and event.buttons() & Qt.MouseButton.LeftButton:
            rect, edges, origin = self._drag
            delta = event.globalPosition().toPoint() - origin
            self.setGeometry(_drag_rect(rect, edges, delta, self.minimumSize()))
            return
        self._drag = None
        edges = self._edges(event.position().toPoint())
        edge, cursor = Qt.Edge, Qt.CursorShape
        if edges in (edge.TopEdge | edge.LeftEdge, edge.BottomEdge | edge.RightEdge):
            self.setCursor(cursor.SizeFDiagCursor)
        elif edges in (edge.TopEdge | edge.RightEdge, edge.BottomEdge | edge.LeftEdge):
            self.setCursor(cursor.SizeBDiagCursor)
        elif edges in (edge.LeftEdge, edge.RightEdge):
            self.setCursor(cursor.SizeHorCursor)
        elif edges:
            self.setCursor(cursor.SizeVerCursor)
        else:
            self.unsetCursor()

    def mouseReleaseEvent(self, event):
        self._drag = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        pos = event.position().toPoint()
        if (
            event.button() == Qt.MouseButton.LeftButton
            and pos.y() < self._view.y()
            and not self._edges(pos)
        ):
            self._toggle()
        else:
            super().mouseDoubleClickEvent(event)
