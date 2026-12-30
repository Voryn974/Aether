"""One short, foreground-only native microphone session for the Assistant."""

from __future__ import annotations

import json
import secrets
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QMicrophonePermission, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication, QMessageBox

from .voice import (
    CLIP_SECONDS,
    RATE,
    SILENCE,
    Converter,
    Utterance,
    VoiceError,
    checked_phrase,
    question,
    transcribe,
)

LOST_PANEL = 5
MAX_SESSION = 10 * 60
PERMISSION_INTERVAL = 0.25


def _check_usage_description():
    if sys.platform != "darwin":
        return
    import plistlib

    # A macOS process without this purpose string may be terminated by the OS.
    info = Path(sys.executable).resolve().parents[1] / "Info.plist"
    if not plistlib.loads(info.read_bytes()).get("NSMicrophoneUsageDescription"):
        raise ValueError


class Microphone:
    """The Qt audio plugin and devices are touched only after affirmative consent."""

    def __init__(self, parent):
        from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices

        device = QMediaDevices.defaultAudioInput()
        if device.isNull():
            raise VoiceError("Connect a microphone and set it as the system input.")
        fmt = QAudioFormat()
        fmt.setSampleRate(RATE)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not device.isFormatSupported(fmt):
            fmt = device.preferredFormat()
        self.convert = Converter(fmt.sampleRate(), fmt.channelCount(), fmt.sampleFormat().name)
        self.limit = fmt.bytesForDuration(250_000)
        self.source = QAudioSource(device, fmt, parent)
        try:
            self.source.setBufferSize(self.limit)
            self.stream = self.source.start()
            if self.stream is None:
                raise VoiceError("Cannot open the default microphone. Check system permissions.")
        except Exception:
            self.close()
            raise

    def read(self):
        from PySide6.QtMultimedia import QtAudio

        if self.source.error() != QtAudio.Error.NoError:
            raise VoiceError("Microphone interrupted. Check the input device and try again.")
        return self.convert.convert(bytes(self.stream.read(self.limit)))

    def close(self):
        try:
            self.source.stop()
        finally:
            self.source.deleteLater()


class VoiceSession(QObject):
    """All state and device operations run on Qt's GUI thread. Only HTTP runs off-thread."""

    recognized = Signal(object, str, str)

    def __init__(self, parent, window):
        super().__init__(parent)
        self.window = window
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._tick)
        self.recognized.connect(self._received)
        self.session = ""
        self.phase = "off"
        self.mode = self.phrase = self.text = ""
        self.failure = ("", "")
        self.next_permission_check = 0.0
        self.device = self.clip = self.dialog = self.stop = None
        qt = QApplication.instance()
        qt.aboutToQuit.connect(self.cancel)
        qt.applicationStateChanged.connect(self._state_changed)

    def _state_changed(self, state):
        # An OS permission prompt can temporarily take focus before capture begins.
        if state != Qt.ApplicationState.ApplicationActive and self.phase != "permission":
            self.cancel()

    def _release(self):
        device = self.device
        self.device = self.clip = None
        if device:
            device.close()

    @Slot()
    def cancel(self):
        self.timer.stop()
        if self.stop:
            self.stop.set()
        self.stop = None
        self.phase = "off"
        self.session = self.mode = self.phrase = self.text = ""
        self._release()
        if self.dialog:
            self.dialog.reject()
            self.dialog = None

    def _fail(self, message):
        self.failure = (self.session, message)
        self.cancel()

    def handle(self, body: bytes) -> dict:
        """Small, strictly shaped control messages only. No file, audio or host fields."""
        try:
            data = json.loads(body.decode("utf-8")) if len(body) <= 512 else None
        except (ValueError, RecursionError):
            data = None
        if not isinstance(data, dict):
            raise VoiceError("Invalid voice request.")
        action = data.get("action")
        if action == "open" and set(data) == {"action", "mode", "phrase"}:
            if self.session:
                raise VoiceError("End the current voice session first.")
            self.phrase = checked_phrase(data["mode"], data["phrase"])
            self.mode = data["mode"]
            self.session = secrets.token_urlsafe(18)
            self.stop = threading.Event()
            self.created = self.last_seen = time.monotonic()
            self.timer.start()
            # Prove the service accepts a silent WAV before requesting any real audio.
            self._recognize(SILENCE, "checking")
            return {"id": self.session}
        if set(data) != {"action", "id"} or not isinstance(data.get("id"), str):
            raise VoiceError("Invalid voice request.")
        if not self.session or data["id"] != self.session:
            if self.failure[0] and self.failure[0] == data["id"]:
                raise VoiceError(self.failure[1])
            raise VoiceError("Voice session ended.")
        if action == "cancel":
            self.cancel()
        elif action == "status":
            self.last_seen = time.monotonic()
            if self.phase == "transcript":
                # Revocation also invalidates a result waiting for the next poll.
                if not self._permission_granted():
                    raise VoiceError(self.failure[1])
                text = self.text
                self.text = ""
                if self.mode == "dictate" and text:
                    self.cancel()
                else:
                    self.phase = "ready"
                return {"phase": "transcript", "text": text}
            if self.device:
                return {
                    "phase": self.phase,
                    "level": self.clip.level,
                    "seconds": self.clip.seconds(),
                }
        elif action == "start" and self.phase == "ready":
            self._start()
        elif action == "finish" and self.mode == "dictate":
            if self.phase == "listening":
                self._finish()
        else:
            raise VoiceError("Wait for the current voice step to finish.")
        return {"phase": self.phase}

    def _recognize(self, pcm, phase):
        self.phase = phase
        stop = self.stop

        def run():
            text = error = ""
            try:
                text = transcribe(pcm, stop.is_set)
            except VoiceError as exc:
                error = str(exc)
            except Exception:
                error = "Local recognition failed. Check whisper-server and try again."
            if not stop.is_set():
                try:
                    self.recognized.emit(stop, text, error)
                except RuntimeError:
                    pass  # The window closed during recognition.

        threading.Thread(target=run, name="aether-voice", daemon=True).start()

    @Slot(object, str, str)
    def _received(self, stop, text, error):
        if stop is not self.stop or stop.is_set():
            return
        if error:
            self._fail(error)
        elif self.phase == "checking":
            self._consent()
        elif self._permission_granted():
            # Discard nonmatching wake clips here, before they reach the renderer.
            self.text = question(text, self.phrase)
            self.phase = "transcript"

    def _consent(self):
        self.phase = "consent"
        box = QMessageBox(self.window)
        self.dialog = box
        box.setWindowTitle("Aether · Microphone access")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText("Allow the default microphone for this voice session?")
        if self.mode == "dictate":
            mode = "Record on demand and insert the transcript into your draft."
        else:
            mode = (
                "Listen between replies and send spoken questions to the selected local chat model."
            )
            if self.phrase:
                mode += f" Only questions starting with “{self.phrase}” go to chat."
        box.setInformativeText(
            mode + "\n\nEach detected clip goes to the program on 127.0.0.1:8178, including speech "
            "before any wake match. Allow only if you trust your whisper-server. "
            "Close Voice to stop. Permission here lasts at most 10 minutes."
        )
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        box.button(QMessageBox.StandardButton.Yes).setText("Allow this session")
        box.finished.connect(self._consent_result)
        box.open()

    def _consent_result(self, result):
        if self.dialog:
            self.dialog.deleteLater()
            self.dialog = None
        if self.phase != "consent":
            return
        if result != QMessageBox.StandardButton.Yes:
            self._fail("Microphone access cancelled.")
            return
        self.phase = "permission"
        try:
            _check_usage_description()
            qt = QApplication.instance()
            permission = QMicrophonePermission()
            stop = self.stop
            if qt.checkPermission(permission) == Qt.PermissionStatus.Undetermined:
                qt.requestPermission(permission, self, lambda *_: self._authorized(stop))
            else:
                self._authorized(stop)
        except Exception:
            self._fail(
                "Microphone permission unavailable. Use the desktop app and check system settings."
            )

    def _authorized(self, stop):
        if stop is not self.stop or self.phase != "permission":
            return
        if self._permission_granted():
            self.last_seen = time.monotonic()
            self.phase = "ready"

    def _permission_granted(self) -> bool:
        """Recheck platform permission without ever reopening a consent prompt."""
        try:
            status = QApplication.instance().checkPermission(QMicrophonePermission())
        except Exception:
            self._fail("Cannot check microphone access. Check system settings and restart Voice.")
            return False
        if status != Qt.PermissionStatus.Granted:
            self._fail("Voice stopped. Allow microphone access in system settings and restart Voice.")
            return False
        self.next_permission_check = time.monotonic() + PERMISSION_INTERVAL
        return True

    def _start(self):
        if QApplication.applicationState() != Qt.ApplicationState.ApplicationActive:
            self.cancel()
            raise VoiceError("Return to Aether to start a voice session.")
        # Hands-free sessions can wait a long time between replies.
        if not self._permission_granted():
            raise VoiceError(self.failure[1])
        try:
            self.clip = Utterance(self.mode != "dictate")
            self.device = Microphone(self)
        except Exception as exc:
            self.cancel()
            if isinstance(exc, VoiceError):
                raise
            raise VoiceError("Cannot start microphone capture. Check your audio input.") from None
        self.started = self.last_audio = time.monotonic()
        self.phase = "listening"

    def _finish(self):
        clip = self.clip
        self._release()
        if not self._permission_granted():
            return
        try:
            pcm = clip.clip()
        except VoiceError as exc:
            self._fail(str(exc))
            return
        self._recognize(pcm, "recognizing")

    def _tick(self):
        now = time.monotonic()
        # An OS consent prompt can suspend renderer timers. The microphone
        # stays closed until the active panel asks to start after consent.
        prompting = self.phase in ("permission", "consent")
        if (
            not prompting and now - self.last_seen > LOST_PANEL
        ) or now - self.created >= MAX_SESSION:
            self._fail("Voice session expired. Start a new session to continue.")
            return
        # Check while the panel is ready, capturing, or waiting on a local
        # response. Do not open the permission service before explicit consent.
        if self.phase in ("ready", "listening", "recognizing", "transcript"):
            if now >= self.next_permission_check and not self._permission_granted():
                return
        if self.phase != "listening":
            return
        try:
            block = self.device.read()
            if block:
                self.last_audio = now
            if now - self.last_audio > 3:
                self._fail(
                    "No audio from the microphone. Check system permission and input settings."
                )
            elif self.clip.feed(block) or (
                self.mode == "dictate" and now - self.started >= CLIP_SECONDS
            ):
                self._finish()
        except VoiceError as exc:
            self._fail(str(exc))
        except Exception:
            self._fail("Microphone disconnected. Check the input device and try again.")
