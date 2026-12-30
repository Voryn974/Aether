"""Drive the real isolated desktop protocol and renderer in a temporary profile."""

import json
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from aether.app import Workspace
from aether.credential_store import CredentialStore


class NoCredentials(CredentialStore):
    """Tests type keys into the real page. Never reach this computer's own store."""

    def __init__(self):
        self.name, self._call = "", None


@contextmanager
def hold_reply(ui, action, fail=False):
    """Delay a real bridge reply without holding the workspace lock."""
    ready, release = Event(), Event()
    dispatch = ui.app.dispatch

    def delayed(name, payload):
        result = dispatch(name, payload)
        if name == action and not ready.is_set():
            ready.set()
            assert release.wait(15)
            if fail:
                raise ValueError(f"Delayed {action} failure")
        return result

    with patch.object(ui.app, "dispatch", delayed):
        try:
            yield ready
        finally:
            release.set()


@contextmanager
def desktop_case(*, capture_dir=None, test_library=None, isolated=False):
    from PySide6.QtTest import QTest
    from PySide6.QtWebEngineCore import QWebEngineDownloadRequest
    from PySide6.QtWidgets import QFileDialog

    from aether import desktop

    desktop.register()
    _qt = desktop.QApplication(["Aether test"])
    errors = []
    desktop.Page.javaScriptConsoleMessage = lambda _s, level, message, line, source: errors.append(
        (level.name, message, line, source)
    )
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch("aether.app.CredentialStore", NoCredentials),
    ):
        root = Path(tmp)
        app = Workspace(
            test_library or root / "models", isolated=isolated, data_root=root / "profile"
        )
        window = desktop.Window(app)
        window.resize(1380, 900)
        window.show()

        def js(script):
            answers = []
            window.page().runJavaScript(script, answers.append)
            end = time.monotonic() + 12
            while not answers and time.monotonic() < end:
                QTest.qWait(15)
            assert answers, f"No renderer response to {script}"
            return answers[0]

        def wait(expression, seconds=5):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                if js("Boolean(" + expression + ")"):
                    return
                # Give Python workers serving the Qt protocol a chance to run
                # even on hosts where QTest holds the GIL during its wait.
                time.sleep(0.012)
                QTest.qWait(45)
            raise AssertionError(
                (
                    expression,
                    js("document.body.innerText + document.querySelector('#memory').textContent"),
                    errors,
                )
            )

        def wait_event(event, seconds=5, description="a desktop worker"):
            # Buttons post work to Qt's scheme handler. A long event.wait()
            # on this thread would also block delivery of the very request
            # (or cancellation) that the simulated worker needs to see.
            deadline = time.monotonic() + seconds
            while not event.wait(0.01):
                QTest.qWait(20)
                if time.monotonic() >= deadline:
                    raise AssertionError(f"Timed out waiting for {description}")

        @contextmanager
        def save_download(path):
            # Chromium can reserve an empty destination before moving the
            # completed .download file into place. Wait for Qt's final state.
            finished = Event()
            downloads = []

            def observe(request):
                downloads.append(request)
                if request.isFinished():
                    finished.set()
                else:
                    request.isFinishedChanged.connect(finished.set)

            signal = window.profile.downloadRequested
            signal.connect(observe)
            try:
                with patch.object(
                    QFileDialog, "getSaveFileName", return_value=(str(path), "")
                ) as picker:
                    yield
                    wait_event(finished, 15, f"Qt to finish saving {path.name}")
                    picker.assert_called_once()
            finally:
                signal.disconnect(observe)
            (request,) = downloads
            assert request.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted, (
                request.state().name,
                request.interruptReasonString(),
            )
            assert path.is_file() and path.stat().st_size == request.receivedBytes()

        def click(selector):
            target = f"document.querySelector({json.dumps(selector)})"
            wait(target + " && !" + target + ".disabled")
            js(target + ".click()")

        def by_text(text):
            target = f'[...document.querySelectorAll("button")].find(x=>x.offsetWidth && x.textContent.trim()==={json.dumps(text)})'
            wait(target)
            js(target + ".click()")

        def write(selector, text):
            js(
                f'{{const el=document.querySelector({json.dumps(selector)});el.value={json.dumps(text)};el.dispatchEvent(new Event("input",{{bubbles:true}}))}}'
            )

        def capture(file):
            if not capture_dir:
                return
            capture_dir.mkdir(parents=True, exist_ok=True)
            QTest.qWait(770)
            assert window.grab().save(str(capture_dir / (file + ".png")))

        def check_size():
            assert not js(
                "Array.from(document.querySelectorAll('main,.screen:not([hidden]),#shell,body')).some(x=>x.scrollWidth>x.clientWidth+2)"
            ), js("document.body.innerText")

        try:
            wait('document.documentElement?.dataset.ready==="yes"', 45)
            assert window.profile.isOffTheRecord()
            yield SimpleNamespace(
                js=js,
                wait=wait,
                wait_event=wait_event,
                save_download=save_download,
                click=click,
                by_text=by_text,
                write=write,
                capture=capture,
                check_size=check_size,
                app=app,
                window=window,
                root=root,
            )
            assert not [e for e in errors if "Error" in e[0]], errors
        finally:
            if errors:
                print(errors, file=sys.stderr)
            window.close()
            window.page().deleteLater()
            QTest.qWait(50)
            app.close()
