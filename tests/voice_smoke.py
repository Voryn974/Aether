"""Drive the real Assistant, native consent and Qt protocol with synthetic audio only."""

from __future__ import annotations

import json
import threading
import time
from collections import deque
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from aether import generation, voice_session
from aether.voice import SILENCE, VoiceError

from .desktop_case import desktop_case
from .instructions_smoke import choose
from .test_voice import LOUD, QUIET


def wait_native(test):
    deadline = time.monotonic() + 5
    while not test():
        QTest.qWait(15)
        time.sleep(0.01)
        assert time.monotonic() < deadline, "Native voice step timed out"


class FakeMic:
    opened = 0
    closed = 0
    speaking = False
    voiced_reads = 0

    def __init__(self, parent):
        assert self.opened == self.closed
        FakeMic.opened += 1

    def close(self):
        FakeMic.closed += 1

    def read(self):
        if self.speaking:
            FakeMic.voiced_reads += 1
        return (LOUD if self.speaking else QUIET) * 2


def exercise(ui):
    native = ui.window.handler.voice
    if ui.js("!!document.querySelector('#rail')"):
        ui.click("#rail [data-screen=chat]")

    def voice(mode="dictate"):
        ui.click("#assistant-voice")
        ui.wait("document.querySelector('#voice-mode')?.value==='dictate'")
        choose(ui, "#voice-mode", mode)

    def open_mic(accepted=True, *, expect_ready=True):
        ui.click("#voice-enable")
        wait_native(lambda: native.dialog)
        assert native.device is None
        button = QMessageBox.StandardButton.Yes if accepted else QMessageBox.StandardButton.Cancel
        native.dialog.button(button).click()
        if accepted and expect_ready:
            ui.wait(
                "!document.querySelector('#voice-hold').hidden || document.querySelector('.voice-signal.listening')"
            )

    def say():
        wait_native(lambda: native.device is not None)
        # Count captured frames. Timer ticks can be delayed on busy build hosts.
        end = FakeMic.voiced_reads + 8
        FakeMic.speaking = True
        try:
            wait_native(lambda: FakeMic.voiced_reads >= end)
        finally:
            FakeMic.speaking = False

    def close():
        ui.click("#close")
        wait_native(lambda: not native.session)
        assert FakeMic.opened == FakeMic.closed

    def transcribe(pcm, cancelled):
        assert native.device is None
        if pcm == SILENCE:
            return ""
        assert LOUD in pcm
        value = recognized.popleft()
        if value == "block":
            waiting.set()
            deadline = time.monotonic() + 6
            while not cancelled() and time.monotonic() < deadline:
                time.sleep(0.01)
            if cancelled():
                interrupted.set()
            return "Late text."
        return value

    def generate(request, **kwargs):
        assert native.device is None
        messages.append(request)
        if request["mode"] == "speech":
            assert request["provider"] == "system"
            return {"mime": "audio/wav", "data": generation._pcm_to_wav(SILENCE)}
        assert request["provider"] == "ollama"
        if request["prompt"] == "Slow answer.":
            thinking.set()
            deadline = time.monotonic() + 6
            while not kwargs["cancelled"]() and time.monotonic() < deadline:
                time.sleep(0.01)
            if kwargs["cancelled"]():
                model_stopped.set()
            return {"text": "Discarded answer."}
        return {"text": "Local reply.", "truncated": request["prompt"] == "next question?"}

    recognized = deque()
    messages = []
    waiting, interrupted = threading.Event(), threading.Event()
    thinking, model_stopped = threading.Event(), threading.Event()
    with (
        patch.object(voice_session, "_check_usage_description"),
        patch.object(QApplication.instance(), "requestPermission") as prompt,
        patch.object(voice_session, "transcribe", side_effect=transcribe) as recognize,
        patch.object(generation, "generate", side_effect=generate),
        patch.object(generation, "discover", return_value=["local-test"]),
        patch.object(
            QApplication.instance(), "checkPermission", return_value=Qt.PermissionStatus.Granted
        ) as permission,
    ):
        voice("chat")
        assert ui.js("document.querySelector('#voice-enable').disabled")
        ui.click("#dialogactions [aria-controls=tips-panel]")
        ui.wait("document.querySelector('#tips-body h3').textContent==='Use the voice assistant'")
        ui.click("#tips-close")
        ui.window.resize(720, 580)
        QTest.qWait(120)
        ui.check_size()
        assert not ui.js(
            "document.querySelector('#dialog').scrollWidth>document.querySelector('#dialog').clientWidth+1"
        )
        ui.window.resize(1380, 900)
        close()
        assert not recognize.called and not permission.called

        voice()
        open_mic(False)
        ui.wait("document.querySelector('.voice-panel .bad').textContent.includes('cancelled')")
        assert not FakeMic.opened and not permission.called
        close()

        voice()
        permission.return_value = Qt.PermissionStatus.Denied
        open_mic(expect_ready=False)
        ui.wait(
            "document.querySelector('.voice-panel .bad').textContent.includes('system settings')"
        )
        assert not FakeMic.opened
        close()

        # Granting a delayed OS prompt after cancellation cannot start an old session.
        voice()
        permission.return_value = Qt.PermissionStatus.Undetermined
        open_mic(expect_ready=False)
        prompt.assert_called_once()
        delayed = prompt.call_args.args[-1]
        close()
        permission.return_value = Qt.PermissionStatus.Granted
        delayed()
        assert not FakeMic.opened and native.phase == "off"

        ui.write("#prompt", "Draft")
        voice()
        recognized.append("synthetic words")
        ui.click("#dialogactions [aria-controls=tips-panel]")
        open_mic()
        assert not ui.js("document.querySelector('#dialog #tips-panel') !== null")
        assert native.phase == "ready" and not FakeMic.opened
        ui.js("""
          window.speechChanges = 0;
          window.speechObserver = new MutationObserver(() => window.speechChanges++);
          window.speechObserver.observe(document.querySelector('#voice-status'), {childList: true});
          document.querySelector('#voice-hold').focus()
        """)
        QTest.qWait(550)
        assert ui.js("window.speechChanges") == 0
        QTest.keyPress(ui.window.focusProxy(), Qt.Key.Key_Space)
        ui.wait("document.querySelector('#voice-status').textContent==='Listening'")
        assert ui.js("window.speechChanges") == 1
        ui.js("window.speechObserver.disconnect()")
        say()
        QTest.keyRelease(ui.window.focusProxy(), Qt.Key.Key_Space)
        ui.wait("document.querySelector('#prompt').value==='Draft synthetic words'")
        assert not messages and not native.session
        voice("chat")
        assert ui.js("document.querySelector('#voice-enable').disabled")
        close()

        # Closing the dialog interrupts a pending native transcription. It
        # must never edit an unsent draft, even if the worker emits a result.
        recognized.append("block")
        voice()
        open_mic()
        ui.click("#voice-once")
        say()
        ui.click("#voice-once")
        ui.wait_event(waiting)
        close()
        ui.wait_event(interrupted)
        assert ui.js("document.querySelector('#prompt').value==='Draft synthetic words'")

        # A grant can change while waiting for a keypress. Start has to
        # recheck it even before the next periodic permission check.
        voice()
        open_mic()
        before = FakeMic.opened
        ui.js("document.querySelector('#voice-once').focus()")
        permission.return_value = Qt.PermissionStatus.Denied
        try:
            native.handle(json.dumps({"action": "start", "id": native.session}).encode())
        except VoiceError as error:
            assert "system settings" in str(error)
        else:
            raise AssertionError("Revoked microphone reopened")
        assert not native.session and FakeMic.opened == before
        ui.wait("document.querySelector('.voice-panel .bad').textContent.includes('system settings')")
        assert ui.js("document.activeElement.id === 'voice-enable'")
        close()

        # A recognized result can be waiting between native receipt and
        # the renderer's status poll. Revocation must discard that result.
        permission.return_value = Qt.PermissionStatus.Granted
        voice()
        open_mic()
        ui.js("document.querySelector('#close').focus()")
        native.phase = "recognizing"
        native._received(native.stop, "Late text.", "")
        assert native.phase == "transcript" and native.text
        permission.return_value = Qt.PermissionStatus.Denied
        try:
            native.handle(json.dumps({"action": "status", "id": native.session}).encode())
        except VoiceError as error:
            assert "system settings" in str(error)
        else:
            raise AssertionError("Revoked transcript reached the renderer")
        assert not native.session and not native.text and not messages
        ui.wait("document.querySelector('.voice-panel .bad').textContent.includes('system settings')")
        assert ui.js("document.querySelector('#prompt').value==='Draft synthetic words'")
        assert ui.js("document.activeElement.id === 'close'")
        close()

        # Do not transcribe an in-flight clip after access is withdrawn.
        for step in ("finish", "tick"):
            permission.return_value = Qt.PermissionStatus.Granted
            voice()
            open_mic()
            ui.click("#voice-once")
            say()
            before = recognize.call_count
            permission.return_value = Qt.PermissionStatus.Undetermined
            if step == "finish":
                native.handle(json.dumps({"action": "finish", "id": native.session}).encode())
            else:
                native.next_permission_check = 0
                native._tick()
            assert not native.session and not native.device and not native.clip
            assert not messages and recognize.call_count == before
            ui.wait("document.querySelector('.voice-panel .bad').textContent.includes('system settings')")
            assert ui.js("document.querySelector('#prompt').value==='Draft synthetic words'")
            close()
        prompt.assert_called_once()

        # If the OS stops answering, stop a pending recognition and ignore
        # the worker's eventual reply. A new session can still ask for consent.
        waiting.clear()
        interrupted.clear()
        permission.return_value = Qt.PermissionStatus.Granted
        recognized.append("block")
        voice()
        open_mic()
        ui.click("#voice-once")
        say()
        ui.click("#voice-once")
        ui.wait_event(waiting)
        permission.side_effect = RuntimeError("permission service unavailable")
        try:
            ui.wait_event(interrupted)
            ui.wait("document.querySelector('.voice-panel .bad').textContent.includes('system settings')")
            assert not native.session and not messages
            assert ui.js("document.querySelector('#prompt').value==='Draft synthetic words'")
        finally:
            permission.side_effect = None
        close()

        ui.write("#prompt", "")
        ui.click("#topmodel")
        ui.click("dialog .choice button")
        ui.wait('document.querySelector("dialog input[aria-label=Ollama]").checked')
        ui.click("#dialogactions .primary")
        recognized.extend(
            ["Unrelated private phrase.", "Hey, Nova! First question?", "Hey Nova, next question?"]
        )
        voice("wake")
        ui.write("#voice-phrase", "Hey Nova")
        open_mic()
        say()
        wait_native(lambda: len(recognized) == 2 and native.device is not None)
        assert not messages
        assert "Unrelated" not in ui.js("document.body.textContent")
        say()
        ui.wait("document.querySelector('.voice-reply').textContent==='Local reply.'")
        assert len(messages) == 1 and messages[0]["prompt"] == "First question?"
        say()
        ui.wait("document.querySelectorAll('#messages .prose').length===2")
        ui.wait("document.querySelector('.voice-cut-off .notice.truncated')")
        assert ui.js("document.querySelectorAll('#messages .notice.truncated').length") == 1
        assert messages[1]["history"] == [
            {"role": "user", "content": "First question?"},
            {"role": "assistant", "content": "Local reply."},
        ]
        assert messages[1]["prompt"] == "next question?"
        wait_native(lambda: native.device is not None)
        ui.js("window.dispatchEvent(new Event('aether-voice-stop'))")
        wait_native(lambda: not native.session)
        assert FakeMic.opened == FakeMic.closed

        # Synthetic playback never touches the audio output device. Capture
        # cannot restart until the player has finished or been stopped.
        ui.js("""window.Audio=class {
          constructor(url){window.player=this;this.url=url}
          play(){this.playing=true;return Promise.resolve()}
          pause(){this.playing=false} removeAttribute(){}
        }""")
        recognized.append("Another prompt.")
        voice("chat")
        ui.js("document.querySelector('#voice-speaker').selectedIndex=1")
        open_mic()
        say()
        ui.wait("window.player?.playing")
        assert messages[-1]["mode"] == "speech" and messages[-1]["prompt"] == "Local reply."
        assert not native.device
        ui.js("window.player.onended()")
        wait_native(lambda: native.device is not None)
        ui.js("window.dispatchEvent(new Event('aether-expired'))")
        wait_native(lambda: not native.session)
        assert not ui.js("window.player.playing")
        assert FakeMic.opened == FakeMic.closed
        assert not recognized

        # The microphone must not be reopened after permission is revoked
        # during hands-free playback, even if the player finishes later.
        recognized.append("Read this answer.")
        voice("chat")
        ui.js("document.querySelector('#voice-speaker').selectedIndex=1")
        open_mic()
        say()
        ui.wait("window.player?.playing")
        before = FakeMic.opened
        permission.return_value = Qt.PermissionStatus.Denied
        ui.wait("document.querySelector('.voice-panel .bad').textContent.includes('system settings')")
        assert not ui.js("window.player.playing")
        assert FakeMic.opened == before and not native.device
        assert not native.session and not recognized
        close()
        permission.return_value = Qt.PermissionStatus.Granted

        recognized.append("Last prompt.")
        voice("chat")
        ui.js("document.querySelector('#voice-speaker').selectedIndex=1")
        open_mic()
        say()
        ui.wait("window.player?.playing")
        before = FakeMic.opened
        close()
        assert not ui.js("window.player.playing")
        QTest.qWait(250)
        assert FakeMic.opened == before and not native.device

        recognized.append("Slow answer.")
        voice("chat")
        open_mic()
        say()
        ui.wait_event(thinking)
        close()
        ui.wait_event(model_stopped)
        ui.wait("document.querySelector('#send').title.includes('Send message')")
        assert "Discarded answer." not in ui.js("document.querySelector('#messages').textContent")

        # Native limits and request validation remain in force if the
        # renderer loses its dialog or tries to change the endpoint.
        with patch.object(voice_session, "transcribe") as worker:
            for fields in (
                {"action": "start", "id": "absent"},
                {"action": "open", "mode": "chat", "phrase": "", "port": 80},
            ):
                try:
                    native.handle(json.dumps(fields).encode())
                except VoiceError:
                    pass
                else:
                    raise AssertionError("Invalid request accepted")
            worker.assert_not_called()
        voice()
        open_mic()
        ui.click("#voice-once")
        wait_native(lambda: native.device is not None)
        native.last_seen -= voice_session.LOST_PANEL + 1
        native._tick()
        assert not native.session and FakeMic.opened == FakeMic.closed
        ui.wait("document.querySelector('.voice-panel .bad').textContent.includes('expired')")
        close()

        voice()
        open_mic()
        ui.click("#voice-once")
        wait_native(lambda: native.device is not None)
        native._state_changed(Qt.ApplicationState.ApplicationInactive)
        assert not native.session and FakeMic.opened == FakeMic.closed
        close()

        with (
            patch.object(ui.app, "isolated", True),
            patch.object(voice_session, "transcribe") as worker,
        ):
            voice()
            ui.click("#voice-enable")
            ui.wait(
                "document.querySelector('.voice-panel .bad').textContent.includes('unavailable')"
            )
            assert not native.session
            worker.assert_not_called()
            close()


if __name__ == "__main__":
    with patch.object(voice_session, "Microphone", FakeMic), desktop_case() as desktop:
        exercise(desktop)
