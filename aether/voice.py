"""In-memory speech segmentation, wake filtering and one fixed local recognizer."""

from __future__ import annotations

import http.client
import io
import json
import math
import re
import secrets
import wave
from array import array
from contextlib import closing

from .genio import _interruptible, _read_bounded

RATE = 16000
CLIP_SECONDS = 30
PORT = 8178
# Each analysis frame contains 20 ms of mono, signed 16-bit PCM.
FRAME_BYTES = RATE * 2 // 50
MAX_BYTES = RATE * 2 * CLIP_SECONDS
SILENCE = bytes(RATE * 2)
FORMATS = {"Int16": "h", "Int32": "i", "Float": "f", "UInt8": "B"}


class VoiceError(ValueError):
    """Only fixed messages, never audio, server replies, device names or transcripts."""


class Converter:
    """Downmix Qt's usual default-device formats and average samples into 16 kHz bins."""

    def __init__(self, rate: int, channels: int, kind: str):
        if kind not in FORMATS or channels not in (1, 2) or not RATE <= rate <= 96_000:
            raise VoiceError("Choose a mono or stereo microphone at 16–96 kHz in system settings.")
        self.rate = rate
        self.channels = channels
        self.code = FORMATS[kind]
        self.frame = array(self.code).itemsize * channels
        self.tail = b""
        self.total = self.count = self.phase = 0

    def convert(self, block: bytes) -> bytes:
        data = self.tail + block
        size = len(data) - len(data) % self.frame
        self.tail = data[size:]
        if self.rate == RATE and self.channels == 1 and self.code == "h":
            return data[:size]
        samples = memoryview(data)[:size].cast(self.code)
        pcm = array("h")
        for i in range(0, len(samples), self.channels):
            value = samples[i]
            if self.channels == 2:
                value = (value + samples[i + 1]) / 2
            if self.code == "f":
                value = min(1, max(-1, value)) * 32767 if math.isfinite(value) else 0
            elif self.code == "i":
                value /= 65536
            elif self.code == "B":
                value = (value - 128) * 256
            self.total += value
            self.count += 1
            self.phase += RATE
            if self.phase >= self.rate:
                pcm.append(int(self.total / self.count))
                self.phase -= self.rate
                self.total = self.count = 0
        return pcm.tobytes()


class Utterance:
    """Keep only a short pre-roll while waiting. Quiet rooms trigger no requests."""

    def __init__(self, automatic: bool):
        self.automatic = automatic
        self.level = 0
        self.voiced = self.quiet = 0
        self.audio = bytearray()
        self.tail = bytearray()

    def feed(self, block: bytes) -> bool:
        """Return True at the duration limit or after 900 ms of trailing silence."""
        self.tail.extend(block)
        while len(self.tail) >= FRAME_BYTES:
            frame = self.tail[:FRAME_BYTES]
            del self.tail[:FRAME_BYTES]
            samples = memoryview(frame).cast("h")
            rms = math.sqrt(sum(n * n for n in samples) / len(samples))
            self.level = min(100, round(rms / 48))
            if rms >= 320:
                self.voiced += 1
                self.quiet = 0
            else:
                self.quiet += 1
                if self.quiet >= 6 and self.voiced < 5:
                    self.voiced = 0
            self.audio.extend(frame)
            if self.automatic and self.voiced < 5:
                del self.audio[: -15 * FRAME_BYTES]
            if len(self.audio) >= MAX_BYTES:
                return True
            if self.automatic and self.voiced >= 5 and self.quiet >= 45:
                return True
        return False

    def clip(self) -> bytes:
        if self.voiced < 5:
            raise VoiceError("No speech detected. Check the input level and try again.")
        return bytes(self.audio)

    def seconds(self) -> int:
        return len(self.audio) // (RATE * 2)


def checked_phrase(mode, phrase) -> str:
    if mode not in ("dictate", "chat", "wake") or not isinstance(phrase, str):
        raise VoiceError("Choose a voice mode.")
    if mode != "wake":
        if phrase:
            raise VoiceError("Choose Wake phrase to use a phrase.")
        return ""
    words = phrase.split()
    if not (2 <= len(phrase) <= 48 and 1 <= len(words) <= 6 and all(w.isalnum() for w in words)):
        raise VoiceError("Use 1–6 words with letters and numbers, up to 48 characters.")
    return " ".join(words)


def question(text: str, phrase: str) -> str:
    """Only pass an exact leading sequence of words and a nonempty question."""
    if not phrase:
        return text
    tokens = iter(re.finditer(r"\w+", text))
    for word in phrase.split():
        token = next(tokens, None)
        if token is None or token.group().casefold() != word.casefold():
            return ""
    rest = text[token.end() :].lstrip(" \t\r\n.,!?:;–—-")
    return rest if any(c.isalnum() for c in rest) else ""


def _multipart(pcm: bytes):
    if not isinstance(pcm, bytes) or not 0 < len(pcm) <= MAX_BYTES or len(pcm) % 2:
        raise VoiceError("Invalid voice clip.")
    wav = io.BytesIO()
    with wave.open(wav, "wb") as stream:
        stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        # A few recognizer versions reject clips shorter than one second.
        stream.writeframes(pcm.ljust(RATE * 2, b"\x00"))
    boundary = secrets.token_hex(24)
    prefix = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="response_format"\r\n\r\njson\r\n'
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="speech.wav"\r\n'
        "Content-Type: audio/wav\r\n\r\n"
    ).encode("ascii")
    body = prefix + wav.getvalue() + f"\r\n--{boundary}--\r\n".encode("ascii")
    return f"multipart/form-data; boundary={boundary}", body


def transcribe(pcm: bytes, cancelled) -> str:
    """Post WAV bytes directly to whisper-server. Never send credentials or follow redirects."""

    def check():
        if cancelled():
            raise VoiceError("Voice session ended.")

    check()
    kind, body = _multipart(pcm)
    headers = {"Content-Type": kind, "Connection": "close", "Accept": "application/json"}
    try:
        with closing(http.client.HTTPConnection("127.0.0.1", PORT, timeout=3)) as client:
            client.connect()
            check()
            client.sock.settimeout(60)
            with _interruptible(client.sock, cancelled, 60):
                check()
                client.request("POST", "/inference", body, headers)
                with client.getresponse() as response:
                    if response.status != 200:
                        raise VoiceError(
                            "Check whisper-server on port 8178. Redirects are blocked."
                        )
                    raw = _read_bounded(response, 64 * 1024, check)
        check()
        result = json.loads(raw.decode("utf-8"))
        text = result.get("text") if isinstance(result, dict) else None
        if not isinstance(text, str) or len(text) > 4000 or "error" in result:
            raise VoiceError("The local recognizer returned an invalid transcript.")
        text = " ".join(text.split())
        if not text.isprintable():
            raise VoiceError("The local recognizer returned an invalid transcript.")
        if re.fullmatch(r"(?:\[.*\]|\(.*\)|[.\s…]+)", text):
            return ""
        return text
    except VoiceError:
        raise
    except (OSError, http.client.HTTPException, RecursionError, ValueError):
        raise VoiceError(
            "Start a trusted whisper-server on 127.0.0.1:8178 and try again."
        ) from None
