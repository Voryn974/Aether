"""Optional, unauthenticated HTTP CONNECT for the public market feeds only."""

from __future__ import annotations

import http.client
import ipaddress
import re
import time
from urllib.parse import urlsplit
from urllib.request import getproxies

from .direct_https import DirectError, check
from .genio import tls_context

EXCHANGE = "api.exchange.coinbase.com"
SENTIMENT = "api.alternative.me"
NEWS = "www.coindesk.com"
_DESTINATIONS = frozenset((EXCHANGE, SENTIMENT, NEWS))
_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_MISSING = "No system proxy is configured for HTTPS. Check your network settings."
_UNSUPPORTED = "The market proxy must be an HTTP CONNECT proxy without credentials or a path."
_FAILED = "Could not reach the feed through the system proxy. Check its settings and try again."


class ProxyError(DirectError):
    """Fixed explanations only. The system proxy address stays private."""


def _system_proxy() -> tuple[str, int]:
    """Use only the HTTPS setting. Never use a fallback or proxy credentials."""
    try:
        raw = getproxies().get("https")
    except (OSError, ValueError, RuntimeError):
        raise ProxyError(_MISSING) from None
    if not raw:
        raise ProxyError(_MISSING)
    # urlsplit strips certain whitespace and controls. Reject them first.
    if (
        not isinstance(raw, str)
        or not re.fullmatch(r"[!-~]{1,512}", raw)
        or any(c in raw for c in "@%?#\\")
    ):
        raise ProxyError(_UNSUPPORTED)
    try:
        url = urlsplit(raw)
        host, port = url.hostname, url.port
        if url.scheme != "http" or not host or url.path not in ("", "/") or port == 0:
            raise ValueError
        if ":" in host:
            ipaddress.IPv6Address(host)
            authority = f"[{host}]"
        else:
            if len(host) > 253 or not all(_DNS_LABEL.fullmatch(s) for s in host.split(".")):
                raise ValueError
            if re.fullmatch(r"[0-9.]+", host):
                ipaddress.IPv4Address(host)
            authority = host
        if port is not None:
            authority += f":{port}"
        if url.netloc.lower() != authority:
            raise ValueError
        return host, port or 80
    except ValueError:
        raise ProxyError(_UNSUPPORTED) from None


class MarketProxyHTTPS(http.client.HTTPSConnection):
    """CONNECT to a fixed market service, then verify TLS for that service."""

    def __init__(self, host, cancelled, deadline):
        if type(host) is not str or host not in _DESTINATIONS:
            raise ProxyError("Unsupported market service.")
        check(cancelled, deadline)
        proxy_host, port = _system_proxy()
        context = tls_context()
        if getattr(context, "keylog_filename", None):
            context.keylog_filename = None
        super().__init__(proxy_host, port, timeout=8, context=context)
        # HTTPSConnection sends only CONNECT before TLS and uses the tunnel
        # destination for both certificate verification and the HTTP Host.
        self.set_tunnel(host, 443)
        self.cancelled = cancelled
        self.deadline = deadline

    def connect(self):
        check(self.cancelled, self.deadline)
        self.timeout = max(0.01, min(8, self.deadline - time.monotonic()))
        try:
            super().connect()
        except (OSError, ValueError, http.client.HTTPException):
            self.close()
            check(self.cancelled, self.deadline)
            raise ProxyError(_FAILED) from None
        check(self.cancelled, self.deadline)
