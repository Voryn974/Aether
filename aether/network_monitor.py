"""A bounded, session-only ledger of outbound HTTP destinations.

The adapter calls destination() after its own route validation and immediately
before reaching out. Neither a URL nor a provider payload is a valid event.
"""

from __future__ import annotations

import contextlib
import re
import threading
import time
from collections import deque
from contextvars import ContextVar

_scope = ContextVar("aether_request_scope", default=None)
_LABELS = {
    "inbox": "Inbox refresh",
    "markets": "Public market data",
    "headlines": "News headlines",
    "lookup": "Model lookup",
    "download": "Model download",
    "update": "Aether updates",
}


def destination(host: str, *, proxy: bool | None = False):
    """Record a validated DNS name only. Never include paths, queries or proxy addresses."""
    report = _scope.get()
    if report is not None and re.fullmatch(r"[a-z0-9.-]{1,253}", host):
        report(host, proxy)


class RequestMonitor:
    def __init__(self):
        self._lock = threading.Lock()
        self._rows = deque(maxlen=100)
        self._epoch = 0

    def clear(self, *, session=False):
        with self._lock:
            if session:
                self._epoch += 1
            self._rows.clear()

    def rows(self):
        with self._lock:
            return [entry.copy() for entry in self._rows]

    @contextlib.contextmanager
    def tracking(self, channel, feature, stopped):
        """A fresh context for this worker, including any polling or redirects."""
        label = feature or _LABELS.get(channel)
        with self._lock:
            epoch = self._epoch

        def report(host, proxy):
            with self._lock:
                if stopped() or epoch != self._epoch or not label:
                    return
                self._rows.appendleft(
                    {
                        "time": time.strftime("%H:%M:%S"),
                        "host": host,
                        "feature": label,
                        "route": "System settings"
                        if proxy is None
                        else "Proxy"
                        if proxy
                        else "Direct",
                    }
                )

        token = _scope.set(report)
        try:
            yield
        finally:
            _scope.reset(token)
