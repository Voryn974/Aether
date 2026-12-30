"""Find, download and start an update through the real interface. No network."""

import os
import sys
from pathlib import Path
from unittest.mock import patch

from aether import updater
from aether.updater import EDITION, Target, Updater
from tests.desktop_case import desktop_case
from tests.test_updater import PUBLIC, Server

TEXT = 'document.querySelector("#dialogbody").textContent'


def open_updates(ui):
    ui.click("#guide")
    ui.by_text("Updates")
    ui.wait('document.querySelector("#update-check")')


def run():
    capture = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    server = Server(content=os.urandom(3 << 20))
    with (
        desktop_case(capture_dir=capture) as ui,
        patch.object(updater, "_other_copies", return_value=0),
    ):
        real = ui.app.updater
        assert real.opener is updater.fetch
        ui.app.updater = Updater(
            ui.root / "profile",
            keys=(PUBLIC,),
            opener=server,
            target=Target("windows", ui.root),
            version="1.0.0",
        )
        open_updates(ui)
        assert "has not checked" in ui.js(TEXT)
        assert not ui.js('document.querySelector("#update-auto").checked')
        assert server.requests == [], "Opening Updates must not contact GitHub"

        # A failed check stays readable in the dialog.
        with patch.object(ui.app.updater, "opener", side_effect=updater.UpdateError("Offline.")):
            ui.click("#update-check")
            ui.wait('document.querySelector(".updates [role=alert]")')
        ui.click("#update-check")
        ui.wait('document.querySelector("#update-next")')
        assert "1.0.1 is available" in ui.js(TEXT) and "A fixture." in ui.js(TEXT)
        assert not ui.js('document.querySelector(".updates [role=alert]")')
        ui.wait('document.querySelector("#guide").classList.contains("has-update")')
        ui.capture("update-available")
        ui.check_size()

        # Interrupt, then resume the same file.
        server.drop = 1 << 20
        ui.click("#update-next")
        ui.wait(TEXT + '.includes("connection was interrupted")')
        assert "Resume download" in ui.js(TEXT)
        ui.capture("update-interrupted")
        server.drop = None
        ui.click("#update-next")
        ui.wait(TEXT + '.includes("Install…")', 10)
        assert server.requests[-1][1] == 1 << 20
        ui.capture("update-ready")

        # Cancelling the review keeps the download and installs nothing.
        ui.click("#update-next")
        ui.wait(TEXT + '.includes("Unsent drafts")')
        ui.capture("update-review")
        ui.by_text("Cancel")
        ui.wait('document.querySelector("#update-next")')
        assert not updater._approved

        ui.js('document.querySelector("#update-auto").click()')
        ui.wait_event(_saved(ui), description="the saved update choice")

        # A locked session offers no network step.
        ui.app.dispatch("lock", {"confirm": True})
        ui.by_text("Done")
        open_updates(ui)
        assert ui.js('document.querySelector("#update-check").disabled')

        with (
            patch.object(updater.subprocess, "Popen") as start,
            patch("aether.desktop.QApplication.quit") as leave,
        ):
            ui.click("#update-next")
            ui.by_text("Close and install")
            ui.wait_event(_called(leave), description="the desktop to close")
            start.assert_not_called()
            updater.finish()
            command = start.call_args[0][0]
            assert f"Aether-{EDITION}-1.0.1-Windows-x64-Setup.exe" in command[0], command

        # The uninstaller opens only after a confirmation and once Aether has closed.
        ui.click("#close")
        with (
            patch.object(updater.subprocess, "Popen") as start,
            patch("aether.desktop.QApplication.quit") as leave,
        ):
            ui.click("#privacy")
            ui.by_text("Uninstall…")
            ui.wait(TEXT + '.includes("Nothing is removed yet")')
            ui.by_text("Close and continue")
            ui.wait_event(_called(leave), description="the desktop to close")
            start.assert_not_called()
            updater.finish()
            assert start.call_args[0][0] == (sys.executable, "--uninstall")


class _Check:
    """Adapt a condition to the desktop helper's event wait."""

    def __init__(self, test):
        self.test = test

    def wait(self, seconds):
        import time

        time.sleep(seconds)
        return self.test()


def _saved(ui):
    return _Check(lambda: ui.app.updater.settings.read()["auto"])


def _called(mock):
    return _Check(lambda: mock.called)


if __name__ == "__main__":
    run()
