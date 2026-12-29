"""One verified HTTPS connection to a public destination.

Callers must restrict the hostname, HTTP method, path and query to their own
fixed endpoints. Nothing here follows redirects or reads proxy settings.
"""

from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import time
from collections.abc import Callable

from .genio import tls_context

_IO_TIMEOUT = 8
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


class DirectError(ValueError):
    """Only fixed, safe explanations may reach the user."""


def check(cancelled: Callable[[], bool], deadline: float) -> None:
    if cancelled():
        raise DirectError("Stopped.")
    if time.monotonic() >= deadline:
        raise DirectError("Request timed out. Try again later.")


def _public_address(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_link_local or ip.is_loopback:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip.scope_id:
            return False
    return not ip.is_unspecified


class DirectHTTPS(http.client.HTTPSConnection):
    """Resolve once and connect to a checked numeric address with the original TLS hostname."""

    def __init__(self, host: str, cancelled: Callable[[], bool], deadline: float):
        if type(host) is not str or len(host) > 253 or not _HOST.fullmatch(host):
            raise DirectError("Invalid service hostname.")
        super().__init__(host, 443, timeout=_IO_TIMEOUT, context=tls_context())
        # Keep TLS session keys out of process-level debugging files.
        if getattr(self._context, "keylog_filename", None):
            self._context.keylog_filename = None
        self.cancelled = cancelled
        self.deadline = deadline

    def connect(self):
        check(self.cancelled, self.deadline)
        records = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        for family, kind, proto, _, address in records[:8]:
            check(self.cancelled, self.deadline)
            if (
                family not in (socket.AF_INET, socket.AF_INET6)
                or kind != socket.SOCK_STREAM
                or address[1] != 443
                or not _public_address(address[0])
            ):
                continue
            # Calling the base implementation here would resolve the hostname again.
            with socket.socket(family, kind, proto) as raw:
                raw.settimeout(max(0.01, min(_IO_TIMEOUT, self.deadline - time.monotonic())))
                try:
                    raw.connect(address)
                except OSError:
                    continue
                check(self.cancelled, self.deadline)
                self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
            return
        raise DirectError("The service could not be reached at a public address.")
