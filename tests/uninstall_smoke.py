"""Drive the uninstaller window over a fictional data folder. Nothing is really uninstalled."""

import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPlainTextEdit, QPushButton

from aether import removal, uninstall
from aether.updater import Target

UID = "a" * 32


class Store:
    name = "Test store"

    def __init__(self):
        self.keys = {("default", "openai")}

    def saved(self, profiles):
        return sorted(self.keys)

    def perform(self, action, profile, provider):
        self.keys.remove((profile, provider))


def wait(check, what):
    end = time.monotonic() + 15
    while not check():
        assert time.monotonic() < end, what
        QTest.qWait(20)


def fill(root):
    for name in (
        "appearance.json",
        "planner.sqlite3",
        f"profiles/{UID}.aether",
        "models/gguf/Chat-0123456789abcdef.gguf",
        f"updates/{removal.EDITION}/setup.log",
        "mine.txt",
    ):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fictional")


def names(root):
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def main():
    qt = QApplication(["Aether test"])
    uninstall.dress(qt)
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(removal, "running", return_value=[]) as running,
        patch.object(removal, "other_edition", return_value=True),
    ):
        root = Path(tmp).resolve() / ".aether"
        app = Path(tmp).resolve() / "Portable"
        (app / "Aether").mkdir(parents=True)

        def show(kind="windows", store=None):
            window = uninstall.Window(root, target=Target(kind, app), credentials=store or Store())
            window.show()
            wait(lambda: window.plan is not None, "The scan did not finish.")
            QTest.qWait(30)
            return window

        def texts(window):
            return "\n".join(label.text() for label in window.findChildren(QLabel))

        def press(window, start):
            page = window.pages.currentWidget()
            (button,) = [b for b in page.findChildren(QPushButton) if b.text().startswith(start)]
            assert button.isEnabled(), start
            button.click()
            QTest.qWait(20)

        # Saved data is unticked, and the default button only removes the app.
        fill(root)
        before = names(root)
        window = show()
        assert {k for k, box in window.boxes.items() if box.isChecked()} == {"updates"}
        assert all(box.accessibleName() for box in window.boxes.values())
        assert window.next.text() == "Uninstall"
        assert f"Aether {removal.OTHER} is also installed" in texts(window)
        assert "1 other item in" in texts(window)
        press(window, "Cancel")
        assert not window.isVisible() and window.command is None and names(root) == before

        window = show()
        press(window, "Uninstall")
        wait(lambda: window.command, "The app removal did not start.")
        assert window.command[0].endswith("unins000.exe") and "/SILENT" in window.command
        assert names(root) == {n for n in before if not n.startswith("updates/")}

        # Saved data needs the second page and its own checkbox.
        fill(root)
        store = Store()
        window = show(store=store)
        press(window, "Select everything")
        assert window.next.text() == "Continue…"
        press(window, "Continue")
        assert not window.next.isEnabled(), "Deletion needs an explicit confirmation."
        assert names(root) == before
        press(window, "Back")
        assert all(box.isChecked() for box in window.boxes.values()), "Back keeps the selection."
        press(window, "Continue")
        window.agree.setChecked(True)

        # An open copy of Aether stops everything.
        running.return_value = ["Aether Base"]
        press(window, "Delete")
        assert "Close Aether Base first" in texts(window) and names(root) == before
        running.return_value = []

        # One stubborn file is reported, and the rest is gone.
        unlink = Path.unlink

        def refuse(path, *args, **kwargs):
            if path.name == "planner.sqlite3":
                raise PermissionError(13, "denied")
            return unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", refuse):
            press(window, "Try again")
            wait(lambda: window.findChildren(QPlainTextEdit), "The failure was not shown.")
        assert window.command is None and names(root) == {"planner.sqlite3", "mine.txt"}
        assert store.keys == set()
        press(window, "Try again")
        wait(lambda: window.command, "The second attempt did not finish.")
        assert names(root) == {"mine.txt"}

        # A system package is removed by the person's own command.
        window = show("deb")
        press(window, "Uninstall")
        (command,) = window.findChildren(QPlainTextEdit)
        assert command.toPlainText() == f"sudo apt remove aether-{removal.EDITION.lower()}"
        window.close()

        # A portable folder goes to the trash, never straight to deletion.
        window = show("portable")
        with patch.object(uninstall.QFile, "moveToTrash", return_value=False) as trash:
            press(window, "Uninstall")
        trash.assert_called_once_with(str(app))
        assert "Move this to the trash yourself" in texts(window) and app.is_dir()
        window.close()

        # A folder with someone's own files stays where it is.
        (app / "thesis.docx").touch()
        window = show("portable")
        with patch.object(uninstall.QFile, "moveToTrash") as trash:
            press(window, "Uninstall")
        trash.assert_not_called()
        assert "holds files that are not part of Aether" in texts(window)
        window.close()

        # Clearing every box is a choice, and going back keeps it.
        fill(root)
        window = show()
        window.boxes["updates"].setChecked(False)
        running.return_value = ["Aether Base"]
        press(window, "Uninstall")
        press(window, "Back")
        assert not any(box.isChecked() for box in window.boxes.values())
        window.close()
    print("Uninstaller window passed.")


if __name__ == "__main__":
    main()
