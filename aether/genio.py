"""Bounded, one-request-at-a-time I/O for generation providers.

No caller-provided hosts, redirects, environment proxy settings, automatic retries,
or logging of responses. The app authorizes the *provider* before constructing a Call.
"""

from __future__ import annotations

import base64
import binascii
import http.client
import json
import re
import secrets
import socket
import ssl
import sys
import threading
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field

from .network_monitor import destination

MIB = 1 << 20
MEDIA_LIMIT = 64 * MIB
CLOUD_HOSTS = {
    "openai": "api.openai.com",
    "anthropic": "api.anthropic.com",
    "gemini": "generativelanguage.googleapis.com",
}
COMMITTEE_LIMIT = 6
LOCAL_PORTS = {"ollama": 11434, "lmstudio": 1234, "llama": 8086, "comfy": 8188}
COMFY_DESKTOP_PORT = 8000


def tls_context() -> ssl.SSLContext:
    """Use verified TLS even when a bundled Mac Python has no developer CA path."""
    context = ssl.create_default_context()
    if sys.platform == "darwin" and not context.cert_store_stats()["x509_ca"]:
        context.load_verify_locations(cafile="/etc/ssl/cert.pem")
    return context


class ChatPiece(str):
    """Only visible reply text is forwarded to the renderer during a local chat."""


def read_chat(response, limit, call):
    """Collect bounded NDJSON or SSE. Ignore hidden reasoning, tools and event metadata."""
    ollama = call.provider == "ollama"
    parts = []
    remaining = limit
    completed = False
    usage = None
    reason = None
    for _ in range(16384):
        call.check()
        line = response.readline(min(65537, remaining + 1))
        if not line:
            break
        remaining -= len(line)
        if remaining < 0 or len(line) > 65536:
            raise GenerationError("Local chat exceeded the response limit.")
        line = line.strip()
        if not line or line.startswith(b":"):
            continue
        if not ollama:
            if not line.startswith(b"data:"):
                continue
            line = line[5:].strip()
            if line == b"[DONE]":
                completed = True
                break
        obj = json.loads(line)
        if not isinstance(obj, dict) or obj.get("error"):
            raise GenerationError("Local model could not complete the chat.")
        if ollama:
            received = obj.get("message", {})
            completed = obj.get("done") is True
            reason = obj.get("done_reason")
            if completed and "eval_count" in obj:
                usage = {
                    "prompt_tokens": obj.get("prompt_eval_count"),
                    "completion_tokens": obj["eval_count"],
                }
        else:
            if isinstance(obj.get("usage"), dict):
                usage = obj["usage"]
            choices = obj.get("choices")
            if not choices:
                continue
            received = choices[0].get("delta") or {}
            reason = choices[0].get("finish_reason") or reason
        content = received.get("content")
        if isinstance(content, str) and content:
            parts.append(content)
            call.progress(0.5, ChatPiece(content))
        if completed:
            break
    if not completed:
        raise GenerationError("Local reply was interrupted. Check your model service.")
    reply = {"content": "".join(parts)}
    if ollama:
        result = {"message": reply, "done_reason": reason}
    else:
        result = {"choices": [{"message": reply, "finish_reason": reason}]}
    if usage:
        result["usage"] = usage
    return result


class GenerationError(ValueError):
    """A fixed, user-facing error. Never include provider bodies, keys or file paths."""


class GenerationInputError(GenerationError):
    """A rejected request, which may include an unsupported model setting."""


def _status_error(code: int) -> GenerationError:
    if 300 <= code < 400:
        return GenerationError("Provider tried to redirect the request. Redirects are blocked.")
    if code in (401, 403):
        return GenerationError("Access denied. Check the provider key and model permissions.")
    if code == 429:
        return GenerationError("Provider limit reached. Check your quota or try again later.")
    if code == 404:
        return GenerationError("Model or endpoint unavailable. Check the model and server version.")
    if code in (400, 422):
        return GenerationInputError("Provider rejected the request. Check the model and inputs.")
    return GenerationError("Provider could not finish this request.")


def _read_bounded(response, limit: int, check: Callable[[], None]) -> bytes:
    length = response.getheader("Content-Length")
    if length is not None and (not re.fullmatch(r"[0-9]{1,10}", length) or int(length) > limit):
        raise GenerationError("Provider response exceeds the size limit.")
    data = bytearray()
    while True:
        check()
        block = response.read(min(65536, limit + 1 - len(data)))
        if not block:
            break
        data.extend(block)
        if len(data) > limit:
            raise GenerationError("Provider response exceeds the size limit.")
    if length is not None and len(data) != int(length):
        raise GenerationError("Incomplete provider response.")
    return bytes(data)


@contextmanager
def _interruptible(sock, cancelled: Callable[[], bool], timeout: float):
    """Wake a blocked read on cancellation or deadline, including slow drips."""
    finished = threading.Event()
    expired = threading.Event()

    def watch():
        import time

        deadline = time.monotonic() + timeout
        while not finished.wait(0.15):
            if time.monotonic() >= deadline:
                expired.set()
            elif not cancelled():
                continue
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            return

    guard = threading.Thread(target=watch, daemon=True)
    guard.start()
    try:
        yield
    finally:
        finished.set()
        guard.join()
        if cancelled():
            raise GenerationError("Generation stopped.") from None
        if expired.is_set():
            raise GenerationError("Provider took too long to respond.") from None


@dataclass(frozen=True)
class ComfyImage:
    """A single sanitized image. The client never chooses a server path or filename."""

    png: bytes = field(repr=False)
    filename: str = field(default_factory=lambda: f"aether_{secrets.token_hex(16)}.png", init=False)

    def multipart(self):
        if (
            not isinstance(self.png, bytes)
            or len(self.png) > 8 * MIB
            or not self.png.startswith(b"\x89PNG\r\n\x1a\n")
        ):
            raise GenerationError("Choose a valid starting image.")
        boundary = secrets.token_hex(24)
        prefix = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="image"; filename="{self.filename}"\r\n'
            "Content-Type: image/png\r\n\r\n"
        ).encode("ascii")
        payload = prefix + self.png + f"\r\n--{boundary}--\r\n".encode("ascii")
        return f"multipart/form-data; boundary={boundary}", payload


@dataclass
class Call:
    provider: str
    key: str = field(default="", repr=False)
    progress: Callable[[float, str], None] = lambda fraction, message: None
    cancelled: Callable[[], bool] = lambda: False

    worker: int = 0
    comfy_desktop: bool = False

    def __post_init__(self):
        if type(self.comfy_desktop) is not bool or (
            self.comfy_desktop and self.provider != "comfy"
        ):
            raise GenerationError("Choose a supported local ComfyUI service.")

    def check(self):
        if self.cancelled():
            raise GenerationError("Generation stopped.")

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json", "Connection": "close"}
        if self.provider in CLOUD_HOSTS or self.provider == "llama":
            if not isinstance(self.key, str) or not re.fullmatch(r"[!-~]{1,2048}", self.key):
                if self.provider == "llama":
                    raise GenerationError("Start a downloaded model in the model library first.")
                raise GenerationError("Add a valid API key for this provider.")
            if self.provider == "anthropic":
                headers.update({"x-api-key": self.key, "anthropic-version": "2023-06-01"})
            elif self.provider == "gemini":
                headers["x-goog-api-key"] = self.key
            else:
                headers["Authorization"] = "Bearer " + self.key
        return headers

    def send(
        self,
        path: str,
        body: dict | ComfyImage | None = None,
        *,
        timeout: int = 240,
        binary: bool = False,
        limit: int = 4 * MIB,
    ) -> dict | bytes:
        self.check()
        headers = self._headers()
        if not path.startswith("/") or path.startswith("//"):
            raise GenerationError("Invalid provider endpoint.")
        port = None
        try:
            if isinstance(body, ComfyImage):
                if self.provider != "comfy" or path != "/api/upload/image" or binary:
                    raise GenerationError("Starting images can only be uploaded to local ComfyUI.")
                headers["Content-Type"], payload = body.multipart()
            else:
                payload = None if body is None else json.dumps(body, allow_nan=False).encode()
            if self.provider in LOCAL_PORTS:
                port = COMFY_DESKTOP_PORT if self.comfy_desktop else LOCAL_PORTS[self.provider]
                if self.worker:
                    if (
                        self.provider != "llama"
                        or type(self.worker) is not int
                        or not 1 <= self.worker <= COMMITTEE_LIMIT
                    ):
                        raise GenerationError("Invalid local worker.")
                    port += self.worker
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=min(timeout, 6))
            elif self.provider in CLOUD_HOSTS:
                connection = http.client.HTTPSConnection(
                    CLOUD_HOSTS[self.provider],
                    timeout=min(timeout, 10),
                    context=tls_context(),
                )
                destination(CLOUD_HOSTS[self.provider])
            else:
                raise GenerationError("Unknown generation service.")
            try:
                connection.connect()
                self.check()
                connection.sock.settimeout(timeout)
                with _interruptible(connection.sock, self.cancelled, timeout):
                    connection.request("GET" if body is None else "POST", path, payload, headers)
                    with connection.getresponse() as response:
                        if response.status != 200:
                            raise _status_error(response.status)
                        if (
                            self.provider in ("ollama", "llama", "lmstudio")
                            and body
                            and body.get("stream")
                        ):
                            return read_chat(response, limit, self)
                        data = _read_bounded(response, limit, self.check)
            finally:
                connection.close()
            if binary:
                return data
            result = json.loads(data)
            if not isinstance(result, dict):
                raise GenerationError("Unexpected provider response.")
            return result
        except GenerationError:
            raise
        except TimeoutError:
            raise GenerationError("Provider took too long to respond.") from None
        except (OSError, http.client.HTTPException):
            if port is not None:
                raise GenerationError(
                    f"Check that the local service is running on port {port}."
                ) from None
            raise GenerationError("Could not securely connect to the cloud provider.") from None
        except (ValueError, TypeError, RecursionError):
            raise GenerationError("Unexpected provider response.") from None


def decode_base64(value: str) -> bytes:
    if isinstance(value, str) and len(value) <= (MEDIA_LIMIT + 2) // 3 * 4:
        try:
            return base64.b64decode(value, validate=True)
        except (ValueError, binascii.Error):
            pass
    raise GenerationError("Invalid or oversized media response.")


def media(data: bytes, mode: str) -> dict:
    """Never feed the browser a provider-supplied URL, file path or MIME type."""
    if not isinstance(data, bytes) or not 12 <= len(data) <= MEDIA_LIMIT:
        raise GenerationError("Missing or oversized media output (64 MiB maximum).")
    mime = None
    if mode == "image" and data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR":
        mime = "image/png"
    elif mode == "image" and data.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif mode in {"image", "video"} and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        mime = "image/webp"
    elif mode == "video" and data[4:8] == b"ftyp":
        mime = "video/mp4"
    elif mode == "video" and data.startswith(b"\x1aE\xdf\xa3"):
        mime = "video/webm"
    elif mode in {"audio", "speech"} and data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        mime = "audio/wav"
    elif mode == "audio" and data.startswith(b"fLaC"):
        mime = "audio/flac"
    elif mode == "audio" and data.startswith((b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
        mime = "audio/mpeg"
    if mime is None:
        raise GenerationError("Provider returned an unsupported media format.")
    return {"data": data, "mime": mime}
