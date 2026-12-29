"""Read recent public headlines for a manually approved market discussion."""

from __future__ import annotations

import http.client
import time
import unicodedata
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from xml.parsers import expat

from .direct_https import DirectError, DirectHTTPS, check
from .market_transport import NEWS as _HOST
from .market_transport import MarketProxyHTTPS, ProxyError
from .network_monitor import destination

_PATH = "/arc/outboundfeeds/rss/"
_MAX_BYTES = 2 << 20
_INVALID = "CoinDesk did not return a supported RSS feed. Try again later."


def _reject(*_):
    raise ValueError(_INVALID)


def parse_headlines(data: bytes) -> dict:
    """Only retain plain titles and UTC dates from top-level RSS channel items."""
    if not data or len(data) > _MAX_BYTES:
        _reject()
    parser = expat.ParserCreate()
    parser.StartDoctypeDeclHandler = _reject
    parser.EntityDeclHandler = _reject
    parser.ExternalEntityRefHandler = _reject
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    path = []
    item = {}
    items = []
    now = datetime.fromtimestamp(time.time(), UTC)
    nodes = 0
    item_path = ["rss", "channel", "item"]

    def start(tag, attributes):
        nonlocal nodes
        nodes += 1
        if len(path) >= 32 or len(attributes) > 64 or nodes > 40000:
            _reject()
        path.append(tag)
        if path == item_path:
            item.clear()

    def content(text):
        if len(path) == 4 and path[:3] == item_path and path[-1] in ("title", "pubDate"):
            name = path[-1]
            item[name] = (item.get(name, "") + text)[:1024]

    def end(tag):
        if path == item_path:
            title = " ".join(item.get("title", "").split())
            title = "".join(c for c in title if not unicodedata.category(c).startswith("C"))
            try:
                value = item.get("pubDate", "").strip()
                stamp = parsedate_to_datetime(value)
                # RFC 2822 -0000 denotes UTC without a known local timezone.
                if not stamp.tzinfo and value.endswith(" -0000"):
                    stamp = stamp.replace(tzinfo=UTC)
                if title and stamp.tzinfo and stamp <= now:
                    items.append((stamp.astimezone(UTC), title[:300]))
            except (ValueError, OverflowError, TypeError):
                pass
        path.pop()

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = content
    try:
        parser.Parse(data, True)
    except (expat.ExpatError, LookupError, UnicodeError):
        raise ValueError(_INVALID) from None
    if not items:
        raise ValueError(
            "No dated CoinDesk headlines available. Check the device clock or retry later."
        )
    # Some feeds interleave older items or publish a scheduled date. Only the
    # most recent already-published titles should enter a research prompt.
    items.sort(key=lambda pair: pair[0], reverse=True)
    return {
        "items": [
            {"title": title, "date": stamp.strftime("%Y-%m-%d %H:%M UTC")}
            for stamp, title in items[:20]
        ]
    }


def read_headlines(cancelled, *, proxy: bool = False):
    if type(proxy) is not bool:
        raise ValueError("Choose whether to use the system proxy.")
    deadline = time.monotonic() + 20
    transport = MarketProxyHTTPS if proxy else DirectHTTPS
    conn = response = None
    try:
        conn = transport(_HOST, cancelled, deadline)
        destination(_HOST, proxy=proxy)
        conn.connect()
        check(cancelled, deadline)
        conn.request(
            "GET",
            _PATH,
            headers={
                "Accept": "application/rss+xml, application/xml, text/xml",
                "Accept-Encoding": "identity",
                "User-Agent": "Aether/0.2 (desktop RSS reader)",
                "Connection": "close",
            },
        )
        response = conn.getresponse()
        if response.status == 429:
            raise ValueError("CoinDesk rate limit reached. Wait before refreshing.")
        if (
            response.status != 200
            or response.getheader("Content-Encoding", "identity").lower() != "identity"
        ):
            raise ValueError("The CoinDesk feed is unavailable. Try again later.")
        length = response.getheader("Content-Length")
        if length is not None and (
            not length.isdecimal() or len(length) > 9 or int(length) > _MAX_BYTES
        ):
            _reject()
        data = bytearray()
        while len(data) <= _MAX_BYTES:
            check(cancelled, deadline)
            block = response.read1(min(32768, _MAX_BYTES + 1 - len(data)))
            if not block:
                break
            data.extend(block)
        check(cancelled, deadline)
        if length is not None and len(data) != int(length):
            raise ValueError("Incomplete CoinDesk feed. Try again later.")
        result = parse_headlines(bytes(data))
        check(cancelled, deadline)
        return result
    except ProxyError:
        raise
    except (DirectError, OSError, http.client.HTTPException):
        if cancelled():
            raise DirectError("Stopped.") from None
        route = "the system proxy" if proxy else "direct HTTPS"
        raise ValueError(
            f"Could not reach CoinDesk via {route}. Check the connection and retry."
        ) from None
    finally:
        if response is not None:
            response.close()
        if conn is not None:
            conn.close()
