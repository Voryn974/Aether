"""The uninstaller window. It opens on its own, never beside a workspace.

Windows Setup's uninstaller opens it from Installed apps. Saved data is kept
unless the person ticks it and then confirms on a second page. Setup's silent
uninstall, updates and reinstalls never come through here.
"""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QFile, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import RELEASE_VERSION, removal, updater
from .credential_store import CredentialStore
from .edition import NAME

UI = Path(__file__).parent / "ui"
MARK = UI / "mark.svg"
# scripts/windows.iss waits for this name before it hands over to this window.
MUTEX = "AetherUninstall" + removal.EDITION

STYLE = """
QWidget { background: #0b0c11; color: #f4f5fb; }
QLabel, QCheckBox { background: transparent; }
QFrame#card { background: #14161e; border: 1px solid #262934; border-radius: 12px; }
QFrame#warning { background: #211b16; border: 1px solid #4a3a26; border-radius: 12px; }
QFrame#line { background: #262934; border: none; max-height: 1px; min-height: 1px; }
QScrollArea { border: none; }
QLabel#muted { color: #a0a3b4; }
QLabel#warn { color: #f0bf80; }
QLabel#section { color: #a0a3b4; font-weight: 600; }
QPushButton { background: #1c1e28; border: 1px solid #30333f; border-radius: 9px;
  padding: 9px 18px; font-weight: 600; }
QPushButton:hover { background: #262934; }
QPushButton:focus { border: 2px solid #a79bff; padding: 8px 17px; }
QPushButton:disabled { color: #6b6e7d; background: #14161e; }
QPushButton#primary { background: #a79bff; border-color: #a79bff; color: #0b0c11; }
QPushButton#primary:hover { background: #bbb1ff; }
QPushButton#primary:focus { border: 2px solid #f4f5fb; }
QPushButton#danger { background: #fc99a9; border-color: #fc99a9; color: #1b0a0e; }
QPushButton#danger:hover { background: #ffb3bf; }
QPushButton#danger:focus { border: 2px solid #f4f5fb; }
QPushButton#danger:disabled, QPushButton#primary:disabled {
  background: #1c1e28; border-color: #30333f; color: #84889a; }
QPushButton#link { background: transparent; border: 1px solid transparent; color: #a79bff;
  padding: 9px 6px; }
QPushButton#link:hover { color: #d0c9ff; }
QPushButton#link:focus { border-color: #a79bff; }
QCheckBox { spacing: 12px; }
QCheckBox::indicator { width: 18px; height: 18px; border: 1px solid #84889a; border-radius: 5px;
  background: #0e1016; }
QCheckBox::indicator:hover, QCheckBox::indicator:focus { border: 2px solid #a79bff;
  width: 16px; height: 16px; }
QCheckBox::indicator:checked { background: #a79bff; border-color: #a79bff; image: url("%CHECK%"); }
QCheckBox::indicator:checked:focus { border-color: #f4f5fb; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 0; }
QScrollBar::handle:vertical { background: #30333f; border-radius: 4px; min-height: 36px; }
QScrollBar::handle:vertical:hover { background: #84889a; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {
  background: none; border: none; width: 0; height: 0; }
QPlainTextEdit { background: #0e1016; border: 1px solid #262934; border-radius: 9px;
  padding: 8px; }
QProgressBar { background: #1c1e28; border: none; border-radius: 4px; max-height: 8px;
  min-height: 8px; }
QProgressBar::chunk { background: #a79bff; border-radius: 4px; }
"""


def size_text(size):
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1000 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "bytes" and size < 100 else f"{size:.0f} {unit}"
        size /= 1000


def amount(group):
    """What a group holds, in the words used for it on every page."""
    if group.accounts:
        return f"{len(group.accounts)} key" + ("s" if len(group.accounts) != 1 else "")
    return size_text(group.size)


def application(target):
    """The folder or bundle that holds this program, or None for a source checkout."""
    if target.kind == "macos":
        bundle = Path(sys.executable).resolve().parents[2]
        return bundle if bundle.suffix == ".app" else None
    return target.root


def folder_size(folder):
    total = 0
    for base, _, names in os.walk(folder):
        for name in names:
            try:
                total += os.lstat(os.path.join(base, name)).st_size
            except OSError:
                continue
    return total


def _label(text, name="", *, size=0, wrap=True):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    if name:
        label.setObjectName(name)
    if size:
        font = QFont(label.font())
        font.setPointSizeF(font.pointSizeF() * size)
        font.setWeight(QFont.Weight.DemiBold)
        label.setFont(font)
    return label


def _button(text, action, name=""):
    button = QPushButton(text)
    button.setObjectName(name)
    button.setAutoDefault(True)
    button.clicked.connect(lambda: action())
    return button


def _row(*parts):
    row = QHBoxLayout()
    row.setSpacing(10)
    for part in parts:
        if part is None:
            row.addStretch(1)
        else:
            row.addWidget(part)
    return row


def _card(name="card"):
    card = QFrame()
    card.setObjectName(name)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(18, 14, 18, 14)
    layout.setSpacing(4)
    return card, layout


def _line():
    line = QFrame()
    line.setObjectName("line")
    return line


class Window(QWidget):
    scanned = Signal(object, object)
    progressed = Signal(int, int, str)
    removed = Signal(object)

    def __init__(self, data_root, *, target=None, credentials=None):
        super().__init__()
        self.data_root = Path(data_root)
        self.target = updater.detect() if target is None else target
        self.app_path = application(self.target)
        # Move a folder only when nothing of the person's own is in it.
        self.whole = bool(self.app_path) and (
            self.target.kind != "portable" or removal.only_package(self.app_path)
        )
        self.credentials = CredentialStore() if credentials is None else credentials
        self.plan = None
        self.boxes = {}
        self.chosen = None  # Until the first list is shown.
        self.command = None  # Started after this window has closed.
        self.busy = False
        self.setWindowTitle("Uninstall " + NAME)
        self.resize(620, 680)
        self.setMinimumSize(480, 420)
        self.pages = QStackedWidget()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 26, 28, 24)
        layout.setSpacing(20)
        layout.addLayout(self._header())
        layout.addWidget(self.pages, 1)
        self.scanned.connect(self._choices)
        self.progressed.connect(self._progress)
        self.removed.connect(self._after_removal)
        self.look()

    def _header(self):
        mark = QLabel()
        mark.setPixmap(QIcon(str(MARK)).pixmap(46, 46))
        self.heading = _label("Uninstall " + NAME, size=1.75)
        self.subtitle = _label("Version " + RELEASE_VERSION, "muted")
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(self.heading)
        words.addWidget(self.subtitle)
        header = QHBoxLayout()
        header.setSpacing(16)
        header.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        header.addLayout(words, 1)
        return header

    def _page(self, title, subtitle, content, footer, focus=None):
        self.heading.setText(title)
        self.subtitle.setText(subtitle)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        inner = QWidget()
        column = QVBoxLayout(inner)
        column.setContentsMargins(0, 0, 12, 0)
        column.setSpacing(12)
        for part in content:
            column.addWidget(part)
        column.addStretch(1)
        area.setWidget(inner)
        layout.addWidget(area, 1)
        layout.addLayout(footer)
        while self.pages.count():
            old = self.pages.widget(0)
            self.pages.removeWidget(old)
            old.deleteLater()
        self.pages.addWidget(page)
        if focus is not None:
            QTimer.singleShot(0, focus.setFocus)

    # Look

    def look(self):
        cancel = _button("Cancel", self.close)
        self._page(
            "Uninstall " + NAME,
            "Looking at what is stored on this computer…",
            [],
            _row(None, cancel),
            cancel,
        )
        threading.Thread(target=self._look, daemon=True).start()

    def _look(self):
        plan = removal.scan(self.data_root, self.credentials)
        info = {
            "size": folder_size(self.app_path) if self.app_path else 0,
            "other": removal.other_edition(),
        }
        self.scanned.emit(plan, info)

    # Choose

    def _choices(self, plan, info):
        self.plan, self.info = plan, info
        self.boxes = {}
        content = [self._application_card()]
        found = [group for group in plan.groups if group.found]
        if found:
            card, column = _card()
            for index, group in enumerate(found):
                if index:
                    column.addSpacing(8)
                    column.addWidget(_line())
                    column.addSpacing(8)
                box = QCheckBox(group.title)
                box.setChecked(not group.saved if self.chosen is None else group.key in self.chosen)
                box.setAccessibleName(f"{group.title}, {amount(group)}")
                box.setAccessibleDescription(group.detail)
                font = QFont(box.font())
                font.setWeight(QFont.Weight.DemiBold)
                box.setFont(font)
                self.boxes[group.key] = box
                column.addLayout(_row(box, None, _label(amount(group), "muted", wrap=False)))
                detail = _label(group.detail, "muted")
                detail.setContentsMargins(32, 0, 0, 0)
                column.addWidget(detail)
            everything = _button("Select everything", self._toggle, "link")
            self.everything = everything
            title = QWidget()
            title.setLayout(
                _row(
                    _label("Also delete from this computer", "section", wrap=False),
                    None,
                    everything,
                )
            )
            title.layout().setContentsMargins(0, 0, 0, 0)
            content += [title, card]
            for box in self.boxes.values():
                box.toggled.connect(self._chosen_changed)
        elif not plan.blocked:
            content.append(_label("Aether has no saved data on this computer.", "muted"))
        for warning in self._warnings():
            card, column = _card("warning")
            column.addWidget(_label(warning, "warn"))
            content.append(card)
        content.append(
            _label(
                "Aether never deletes what you keep elsewhere: Obsidian vaults, exported files, "
                "backups you saved, and model folders you chose yourself.",
                "muted",
            )
        )
        cancel = _button("Cancel", self.close)
        self.next = _button("Uninstall", self._continue, "primary")
        files = _button("See every file", self._files, "link") if found else None
        footer = _row(files, None, cancel, self.next) if files else _row(None, cancel, self.next)
        self._page(
            "Uninstall " + NAME,
            "Your saved data stays unless you tick it.",
            content,
            footer,
            cancel,
        )
        self._chosen_changed()

    def _application_card(self):
        card, column = _card()
        name = _label("The " + NAME + " app", wrap=False)
        font = QFont(name.font())
        font.setWeight(QFont.Weight.DemiBold)
        name.setFont(font)
        size = size_text(self.info["size"]) if self.app_path else ""
        column.addLayout(_row(name, None, _label(size, "muted", wrap=False)))
        where = {
            "windows": "Removed with its Start menu and desktop shortcuts",
            "macos": "Moved to the Trash",
            "portable": "Its folder is moved to the trash"
            if self.whole
            else "Its folder also holds other files, so you delete the app yourself",
            "deb": "Removed with one command, shown at the end",
        }.get(self.target.kind, "This copy runs from source. Delete its folder yourself")
        column.addWidget(_label(where + (f"\n{self.app_path}" if self.app_path else "."), "muted"))
        return card

    def _warnings(self):
        if self.info["other"]:
            yield (
                f"Aether {removal.OTHER} is also installed and uses the same saved data. "
                f"Anything you delete here is gone from Aether {removal.OTHER} too."
            )
        if self.plan.blocked:
            yield self.plan.blocked
        if self.plan.unread:
            yield (
                "Saved API keys could not be checked. If you saved any, remove them in "
                f"{self.credentials.name}. They start with “Aether”."
            )
        if self.plan.kept:
            count = len(self.plan.kept)
            yield (
                f"{count} other item{'s' if count != 1 else ''} in Aether’s data folder "
                "will be kept. See every file for the list."
            )

    def _toggle(self):
        every = not all(box.isChecked() for box in self.boxes.values())
        for box in self.boxes.values():
            box.setChecked(every)

    def _chosen_changed(self):
        self.chosen = {key for key, box in self.boxes.items() if box.isChecked()}
        if self.boxes:
            full = len(self.chosen) == len(self.boxes)
            self.everything.setText("Clear selection" if full else "Select everything")
        self.next.setText("Continue…" if self._saved() else "Uninstall")

    def _groups(self):
        return [group for group in self.plan.groups if group.key in self.chosen]

    def _saved(self):
        return [group for group in self._groups() if group.saved]

    def _files(self):
        lines = []
        for group in self.plan.groups:
            if group.found:
                lines.append(f"{group.title} · {amount(group)}")
                lines += [f"  {item.path}  ({size_text(item.size)})" for item in group.items]
                lines += [f"  {provider}, profile {uid}" for uid, provider in group.accounts]
                lines.append("")
        if self.plan.kept:
            lines += ["Always kept", *(f"  {path}" for path in self.plan.kept)]
        dialog = QDialog(self)
        dialog.setWindowTitle("Files Aether stored")
        dialog.resize(720, 480)
        text = QPlainTextEdit("\n".join(lines).strip())
        text.setReadOnly(True)
        text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        text.setAccessibleName("Files Aether stored")
        text.setTabChangesFocus(True)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)
        layout.addWidget(text)
        layout.addLayout(_row(None, _button("Close", dialog.accept)))
        dialog.exec()

    # Confirm

    def _continue(self):
        if self._saved():
            return self._confirm()
        self._start()

    def _confirm(self):
        groups = self._groups()
        card, column = _card()
        for index, group in enumerate(groups):
            if index:
                column.addSpacing(6)
            column.addLayout(
                _row(
                    _label(group.title, wrap=False),
                    None,
                    _label(amount(group), "muted", wrap=False),
                )
            )
        content = [_label("This will be deleted for good:"), card]
        notes = ["Deleted data does not go to the recycle bin. Only a backup can bring it back."]
        if "profiles" in self.chosen:
            notes.append(
                "To keep a protected profile, cancel, open Aether and choose Profiles, Save backup."
            )
        if self.info["other"]:
            notes.append(f"Aether {removal.OTHER} uses this data too and will lose it.")
        warning, column = _card("warning")
        column.setSpacing(8)
        for note in notes:
            column.addWidget(_label(note, "warn"))
        content.append(warning)
        stays = [g.title for g in self.plan.groups if g.found and g.key not in self.chosen]
        if stays:
            content.append(_label("Staying on this computer: " + ", ".join(stays) + ".", "muted"))
        agree = QCheckBox("I understand this cannot be undone")
        content.append(agree)
        back = _button("Back", lambda: self._choices(self.plan, self.info))
        size = sum(group.size for group in groups)
        delete = _button(
            f"Delete {size_text(size)} and uninstall" if size else "Delete and uninstall",
            self._start,
            "danger",
        )
        delete.setEnabled(False)
        agree.toggled.connect(delete.setEnabled)
        self.agree, self.next = agree, delete
        self._page(
            "Delete your saved data?",
            "Check the list once more.",
            content,
            _row(None, back, delete),
            back,
        )

    # Remove

    def _start(self):
        """Every path to deletion comes through here."""
        open_ = removal.running()
        conflict = ""
        if open_:
            conflict = "Close " + " and ".join(open_) + " first, then try again."
        elif "profiles" in self.chosen:
            try:
                removal.check_profiles(self.plan)
            except ValueError as error:
                conflict = f"{error} Close it, then try again."
        if conflict:
            retry = _button("Try again", self._start, "primary")
            back = _button("Back", lambda: self._choices(self.plan, self.info))
            return self._page(
                "Aether is still open",
                "Nothing has been removed.",
                [_label(conflict)],
                _row(None, back, retry),
                retry,
            )
        if not self.chosen:
            return self._remove_application()
        self.busy = True
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 0)
        self.bar.setAccessibleName("Deleting")
        self.status = _label("Starting…", "muted")
        self._page(
            "Deleting your selection",
            "This usually takes a few seconds.",
            [self.bar, self.status],
            _row(None),
        )
        threading.Thread(
            target=self._remove, args=(self.plan, set(self.chosen)), daemon=True
        ).start()

    def _remove(self, plan, chosen):
        try:
            outcome = removal.remove(plan, chosen, self.credentials, self.progressed.emit)
        except Exception as error:
            groups = [group for group in plan.groups if group.key in chosen]
            outcome = removal.Outcome(failed=[("Your selection", str(error))], remaining=groups)
        self.removed.emit(outcome)

    def _progress(self, done, total, title):
        self.bar.setRange(0, max(total, 1))
        self.bar.setValue(done)
        self.status.setText(title)

    def _after_removal(self, outcome):
        self.busy = False
        if not outcome.failed:
            return self._remove_application()
        self.remaining = outcome.remaining
        text = QPlainTextEdit("\n".join(f"{name}\n  {why}" for name, why in outcome.failed))
        text.setReadOnly(True)
        text.setMinimumHeight(180)
        text.setTabChangesFocus(True)
        text.setAccessibleName("What could not be deleted")
        retry = _button("Try again", self._retry, "primary")
        count = len(outcome.failed)
        self._page(
            f"{count} item{'s' if count != 1 else ''} could not be deleted",
            "Everything else you chose is gone. The app is still installed.",
            [text],
            _row(
                None,
                _button("Keep the app", self.close),
                _button("Uninstall anyway", self._remove_application),
                retry,
            ),
            retry,
        )

    def _retry(self):
        """Offer only what the person already approved and is still there."""
        self.plan.groups = self.remaining
        self._start()

    def _remove_application(self):
        kind = self.target.kind
        if kind == "windows":
            # Setup's own uninstaller waits for this process, removes the program
            # and its shortcuts, and says so at the end.
            self.command = (
                str(self.target.root / "unins000.exe"),
                "/SILENT",
                "/NORESTART",
                f"/AETHERPID={os.getpid()}",
            )
            return self.close()
        if kind == "deb":
            return self._command_page()
        if kind and self.whole and QFile.moveToTrash(str(self.app_path)):
            return self._finished("It is in the trash until you empty it.")
        if not self.app_path:
            where = "This copy runs from source. Delete its folder yourself."
        elif self.whole:
            where = f"Move this to the trash yourself:\n{self.app_path}"
        else:
            where = (
                f"{self.app_path} also holds files that are not part of Aether, so nothing in it "
                "was moved. Delete Aether, Aether-Isolated and the other files that came with it."
            )
        self._finished(where, removed=False)

    def _command_page(self):
        command = f"sudo apt remove aether-{removal.EDITION.lower()}"
        text = QPlainTextEdit(command)
        text.setReadOnly(True)
        text.setMaximumHeight(48)
        text.setTabChangesFocus(True)
        text.setAccessibleName("Command")
        copy = _button("Copy command", lambda: QApplication.clipboard().setText(command), "primary")
        self._page(
            "One step left",
            "Aether was installed as a system package.",
            [
                _label("Run this in a terminal. It asks for your administrator password."),
                text,
                *self._remaining(),
            ],
            _row(None, copy, _button("Done", self.close)),
            copy,
        )

    def _finished(self, detail, *, removed=True):
        done = _button("Done", self.close, "primary")
        self._page(
            f"{NAME} was removed" if removed else "One step left",
            "Thanks for trying Aether." if removed else "The app is still on this computer.",
            [_label(detail), *self._remaining()],
            _row(None, done),
            done,
        )

    def _remaining(self):
        if os.path.lexists(self.data_root):
            yield _label(f"Your remaining data is in {self.data_root}.", "muted")

    def closeEvent(self, event):
        if self.busy:
            return event.ignore()
        super().closeEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            return self.close()
        super().keyPressEvent(event)


def dress(qt):
    """One fixed dark look, matching the installer. Fusion draws the same controls everywhere."""
    qt.setStyle("Fusion")
    qt.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    palette = QPalette()
    role = QPalette.ColorRole
    for name, color in {
        role.Window: "#0b0c11",
        role.WindowText: "#f4f5fb",
        role.Base: "#1c1e28",
        role.Text: "#f4f5fb",
        role.Button: "#1c1e28",
        role.ButtonText: "#f4f5fb",
        role.Highlight: "#a79bff",
        role.HighlightedText: "#0b0c11",
        role.Accent: "#a79bff",
    }.items():
        palette.setColor(name, QColor(color))
    qt.setPalette(palette)
    qt.setStyleSheet(STYLE.replace("%CHECK%", (UI / "check.svg").as_posix()))
    qt.setWindowIcon(QIcon(str(MARK)))


def _announce():
    """Tell Setup's uninstaller that this window opened. False if one is open already."""
    if sys.platform != "win32":
        return True
    import ctypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    # Kept until this process exits.
    kernel.CreateMutexW(None, False, MUTEX)
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def run(data_root, *, check=False):
    qt = QApplication(sys.argv[:1])
    qt.setApplicationName("Uninstall " + NAME)
    dress(qt)
    window = Window(data_root)
    if check:
        window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    window.show()
    if not _announce():
        return 0
    if not check:
        window.raise_()
        window.activateWindow()
    else:
        window.scanned.connect(lambda *_: QTimer.singleShot(200, window.close))
    result = qt.exec()
    if window.command and not check:
        updater.launch(window.command)
    return result
