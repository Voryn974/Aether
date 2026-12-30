"""Small, bounded, in-memory queue. The queue does not persist its data."""

from __future__ import annotations

import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field

from .genio import ChatPiece
from .network_monitor import RequestMonitor


@dataclass
class Job:
    channel: str
    outbound: str
    feature: str = ""
    provider: str = ""
    stop: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    done: float = 0
    progress: float = 0
    message: str = "Starting…"
    result: dict | None = None
    error: str = ""
    pieces: list[str] = field(default_factory=list)


class Jobs:
    """Call public methods while holding the shared lock."""

    def __init__(self, lock: threading.RLock):
        self.lock = lock
        self.tasks: OrderedDict[str, Job] = OrderedDict()
        self.monitor = RequestMonitor()

    def prune(self):
        now = time.monotonic()
        for key, job in list(self.tasks.items()):
            if job.done and now - job.done > 300:
                del self.tasks[key]

    def active(self, channel):
        return [j for j in self.tasks.values() if j.channel == channel and not j.done]

    def submit(
        self, channel: str, outbound: str, work: Callable, *, feature="", provider=""
    ) -> str:
        self.prune()
        if len(self.tasks) >= 32:
            raise ValueError("Too many uncollected results. Please wait or restart Aether.")
        if channel in {
            "runtime",
            "download",
            "media",
            "lookup",
            "markets",
            "headlines",
            "models",
            "update",
        } and self.active(channel):
            raise ValueError("Another job of this kind is running. Wait for it to finish.")
        if channel == "media" and any(j.channel == channel for j in self.tasks.values()):
            raise ValueError("Finish collecting the previous media result first.")
        if channel == "chat" and len(self.active(channel)) >= 6:
            raise ValueError("There are already six active chats. Please wait.")
        uid = secrets.token_urlsafe(20)
        job = Job(channel, outbound, feature=feature, provider=provider)
        self.tasks[uid] = job

        def report(fraction, message):
            with self.lock:
                job.progress = max(0, min(1, float(fraction)))
                if isinstance(message, ChatPiece):
                    job.pieces.append(message)
                else:
                    job.message = str(message)[:200]

        def run():
            data = None
            error = ""
            try:
                if not job.stop.is_set():
                    with self.monitor.tracking(channel, feature, job.stop.is_set):
                        data = work(report, job.stop.is_set)
            except (ValueError, RuntimeError) as exc:
                error = str(exc)[:400] or "Request failed."
            except Exception:
                # Transport, OS and programming exceptions may contain request details.
                error = "The operation failed. Check your runtime, storage and settings."
            finally:
                with self.lock:
                    job.done = time.monotonic()
                    job.error = "Stopped." if job.stop.is_set() else error
                    job.result = None if job.error else data

        job.thread = threading.Thread(target=run, daemon=True, name=f"aether-{channel}")
        job.thread.start()
        return uid

    def get(self, uid: str):
        self.prune()
        if uid not in self.tasks:
            raise ValueError("Result expired. Try again.")
        return self.tasks[uid]

    def status(self, uid: str):
        job = self.get(uid)
        if not job.done:
            chunk = "".join(job.pieces)
            job.pieces.clear()
            return {
                "chunk": chunk,
                "status": "running",
                "progress": job.progress,
                "message": "Stopping…" if job.stop.is_set() else job.message,
            }
        if job.error:
            del self.tasks[uid]
            return {"status": "error", "message": job.error}
        result = job.result or {}
        if "data" in result:
            return {"status": "media", "mime": result["mime"]}
        del self.tasks[uid]
        return {"status": "done", "result": result}

    def media(self, uid: str):
        job = self.get(uid)
        if not job.done or not job.result or "data" not in job.result:
            raise ValueError("Media is unavailable.")
        del self.tasks[uid]
        return job.result["mime"], job.result["data"]

    def cancel(self, uid: str):
        job = self.get(uid)
        if job.done:
            del self.tasks[uid]
        else:
            job.stop.set()

    def revoke(self, permission: str, *, feature=None, provider=None):
        for job in self.tasks.values():
            if (
                job.outbound == permission
                and not job.done
                and (feature is None or feature == job.feature)
                and (provider is None or provider == job.provider)
            ):
                job.stop.set()
