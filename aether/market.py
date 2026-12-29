"""Read-only, session-scoped market observations and offline chart data.

There is no account, credential, broker or order endpoint in this module.
"""

from __future__ import annotations

import csv
import http.client
import io
import json
import math
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime

from .direct_https import DirectError, DirectHTTPS, check
from .market_transport import EXCHANGE as _EXCHANGE
from .market_transport import SENTIMENT as _SENTIMENT
from .market_transport import MarketProxyHTTPS, ProxyError
from .network_monitor import destination

SYMBOLS = ("BTC", "ETH", "SOL", "ADA", "AVAX", "DOGE", "LINK", "LTC", "XRP", "BCH")
_STEPS = {"1h": 3600, "1d": 86400}
_COUNT = 90
_MAX_SYMBOLS = 6
_MAX_CSV = 64 * 1024
_INDEX_PATH = "/fng/?limit=1&format=json"
_SOURCE = "Coinbase Exchange"
_TIMESTAMP = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"
_CANDLES = re.compile(
    rf"/products/(?:{'|'.join(SYMBOLS)})-USD/candles\?granularity=(?:3600|86400)"
    rf"&start={_TIMESTAMP}&end={_TIMESTAMP}"
)
_NUMBER = re.compile(r"(?:[0-9]{1,20}(?:\.[0-9]{1,20})?|\.[0-9]{1,20})(?:[Ee][+-]?[0-9]{1,2})?")
_CSV_HEADER = ["time", "open", "high", "low", "close", "volume"]
_SINCE = 1230768000  # 2009-01-01 UTC
Cancelled = Callable[[], bool]


class _DataError(ValueError):
    """A fixed message with no remote text or private CSV fields."""


def _selection(symbol: str, interval: str):
    if type(symbol) is not str or symbol not in SYMBOLS:
        raise ValueError("Select a listed USD market.")
    if type(interval) is not str or interval not in _STEPS:
        raise ValueError("Choose hourly or daily candles.")


def validate_request(symbols: list[str], interval: str, sentiment: bool) -> None:
    if type(symbols) is not list or not 1 <= len(symbols) <= _MAX_SYMBOLS:
        raise ValueError("Select one to six markets.")
    for symbol in symbols:
        _selection(symbol, interval)
    if len(set(symbols)) != len(symbols):
        raise ValueError("Choose distinct markets.")
    if type(sentiment) is not bool:
        raise ValueError("Choose whether to include market sentiment.")


def _utc(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _number(value: object, *, volume=False) -> float:
    if type(value) is str and _NUMBER.fullmatch(value):
        value = float(value)
    if type(value) not in (int, float) or not 0 <= value <= (1e15 if volume else 1e12):
        raise _DataError("Check for missing, negative or invalid price and volume values.")
    if value < 1e-12 and not (volume and value == 0):
        raise _DataError("Prices must be positive and values must be at least 0.000000000001.")
    return float(value)


def _bar(timestamp: int, prices: list, step: int, now: int) -> dict:
    if type(timestamp) is not int or not _SINCE <= timestamp <= now or timestamp % step:
        raise _DataError("Use past or current times aligned to the UTC candle interval.")
    opening, high, low, close = (_number(value) for value in prices[:4])
    volume = _number(prices[4], volume=True)
    if low > min(opening, close) or high < max(opening, close):
        raise _DataError("High and low must contain both the open and close.")
    return {
        "time": timestamp,
        "open": opening,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
    }


def _snapshot(
    symbol: str, interval: str, source: str, rows: list[dict], now: int
) -> tuple[dict, list[str]]:
    step = _STEPS[interval]
    if len({row["time"] for row in rows}) != len(rows):
        raise _DataError("Duplicate candle times are not supported.")
    completed = [row for row in rows if row["time"] + step <= now]
    completed.sort(key=lambda row: row["time"])
    if source == _SOURCE and len(completed) < 50:
        raise _DataError("The exchange returned fewer than 50 completed candles.")
    if len(completed) < 21:
        raise _DataError("Provide at least 21 completed candles for comparison.")
    candles = completed[-_COUNT:]
    last, previous = candles[-1], candles[-2]
    end = last["time"] + step
    warnings = []
    if source == "Imported CSV":
        if len(completed) < len(rows):
            warnings.append("The candle still in progress was skipped.")
        if len(completed) > _COUNT:
            warnings.append("Showing the latest 90 completed candles.")
    if last["time"] - candles[0]["time"] != step * (len(candles) - 1):
        warnings.append(f"{symbol} has gaps. Missing intervals are not filled in.")
    change = ratio = None
    if last["time"] - previous["time"] == step:
        change = (last["close"] / previous["close"] - 1) * 100
    if last["time"] - candles[-21]["time"] == 20 * step:
        prior = math.fsum(row["volume"] for row in candles[-21:-1]) / 20
        if prior > 0:
            ratio = last["volume"] / prior
    return {
        "symbol": symbol,
        "pair": symbol + "-USD",
        "interval": interval,
        "source": source,
        "synthetic": source == "Synthetic example",
        "asOf": _utc(end),
        "stale": end < now - now % step,
        "close": last["close"],
        "volumeRatio": ratio,
        "changePct": change,
        "candles": candles,
    }, warnings


def _result() -> dict:
    return {"snapshots": [], "errors": [], "sentiment": None, "warnings": []}


def _one(symbol: str, interval: str, source: str, rows: list[dict], now: int) -> dict:
    result = _result()
    snapshot, warnings = _snapshot(symbol, interval, source, rows, now)
    result["snapshots"].append(snapshot)
    result["warnings"].extend(warnings)
    return result


def _csv_time(value: str, interval: str) -> int:
    if re.fullmatch(r"[0-9]{9,10}", value):
        return int(value)
    if interval == "1d" and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        value += "T00:00:00Z"
    if not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}(?::[0-9]{2})?(?:Z|\+00:00)", value
    ):
        raise _DataError("Use Unix seconds or an ISO date and time in UTC.")
    try:
        return int(datetime.fromisoformat(value).timestamp())
    except (ValueError, OSError, OverflowError):
        raise _DataError("Check the UTC date and time.") from None


def parse_csv(symbol: str, interval: str, text: str) -> dict:
    """Parse a bounded pasted table without reading any file or following any link."""
    _selection(symbol, interval)
    if type(text) is not str or len(text) > _MAX_CSV or not text.strip():
        raise _DataError("Choose nonempty UTF-8 CSV text of up to 64 KiB.")
    try:
        size = len(text.encode("utf-8"))
    except UnicodeError:
        raise _DataError("Choose UTF-8 text.") from None
    if size > _MAX_CSV:
        raise _DataError("The CSV exceeds 64 KiB.")
    now = int(time.time())
    table = csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
    rows = []
    try:
        header = next(table, [])
        if [field.strip().lower() for field in header] != _CSV_HEADER:
            raise _DataError("Use the header time,open,high,low,close,volume.")
        for row in table:
            if not row:
                continue
            if len(rows) >= 300:
                raise _DataError("Choose at most 300 candle rows.")
            if len(row) != 6 or any("\n" in value or "\r" in value for value in row):
                raise _DataError(f"Expected six fields on line {table.line_num}.")
            try:
                timestamp = _csv_time(row[0].strip(), interval)
                rows.append(
                    _bar(timestamp, [value.strip() for value in row[1:]], _STEPS[interval], now)
                )
            except _DataError as exc:
                raise _DataError(f"Line {table.line_num}. {exc}") from None
    except csv.Error:
        raise _DataError("Check commas and quoting in the CSV.") from None
    return _one(symbol, interval, "Imported CSV", rows, now)


def sample(symbol: str, interval: str) -> dict:
    """Deterministic practice values. No historical prices or provider requests."""
    _selection(symbol, interval)
    now = int(time.time())
    step = _STEPS[interval]
    end = now - now % step
    seed = SYMBOLS.index(symbol)
    close = 100 + seed * 13
    rows = []
    for i in range(_COUNT):
        phase = i + seed * 9
        opening = close
        close = round(
            opening * (1.001 + 0.013 * math.sin(phase / 3.7) + 0.009 * math.cos(phase * 1.9)), 5
        )
        high = round(max(opening, close) + 0.8 + 0.55 * math.cos(phase), 5)
        low = round(min(opening, close) - 0.7 - 0.5 * math.sin(phase), 5)
        volume = round(750 + 290 * math.cos(phase / 2.3) + 180 * math.sin(phase * 1.7), 2)
        if i == _COUNT - 1 and seed % 2 == 0:
            volume *= 2.8
        rows.append(
            _bar(
                end - (_COUNT - i) * step, [opening, high, low, close, round(volume, 2)], step, now
            )
        )
    return _one(symbol, interval, "Synthetic example", rows, now)


def _read(response, limit: int, cancelled: Cancelled, deadline: float):
    if response.status == 429:
        raise _DataError("Rate limit reached. Wait before refreshing.")
    if response.status != 200:
        raise _DataError("The market service could not complete this request. Try again later.")
    content_type = response.getheader("Content-Type", "").split(";", 1)[0].strip().lower()
    if (
        content_type != "application/json"
        or response.getheader("Content-Encoding", "identity").lower() != "identity"
    ):
        raise _DataError("The market service returned an unsupported response format.")
    length = response.getheader("Content-Length")
    if length is not None and (not re.fullmatch(r"[0-9]{1,10}", length) or int(length) > limit):
        raise _DataError("The market response exceeded the size limit.")
    body = bytearray()
    while True:
        check(cancelled, deadline)
        chunk = response.read1(min(16384, limit + 1 - len(body)))
        if not chunk:
            break
        body.extend(chunk)
        if len(body) > limit:
            raise _DataError("The market response exceeded the size limit.")
    if length is not None and len(body) != int(length):
        raise _DataError("Incomplete market data. Try again later.")
    return json.loads(body.decode("utf-8"))


def _public_json(host: str, path: str, cancelled: Cancelled, *, proxy: bool = False):
    if host == _EXCHANGE and _CANDLES.fullmatch(path):
        limit = 128 * 1024
    elif host == _SENTIMENT and path == _INDEX_PATH:
        limit = 8192
    else:
        raise _DataError("Unsupported market endpoint.")
    deadline = time.monotonic() + 15
    check(cancelled, deadline)
    try:
        transport = MarketProxyHTTPS if proxy else DirectHTTPS
        connection = transport(host, cancelled, deadline)
        try:
            destination(host, proxy=proxy)
            connection.connect()
            check(cancelled, deadline)
            connection.request(
                "GET",
                path,
                headers={
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                    "User-Agent": "AetherDesktop/0.2",
                    "Connection": "close",
                },
            )
            with connection.getresponse() as response:
                data = _read(response, limit, cancelled, deadline)
                check(cancelled, deadline)
                return data
        finally:
            connection.close()
    except _DataError:
        raise
    except ProxyError as exc:
        raise _DataError(str(exc)) from None
    except (DirectError, OSError, http.client.HTTPException):
        if cancelled():
            raise DirectError("Stopped.") from None
        route = "the system proxy" if proxy else "direct HTTPS"
        raise _DataError(
            f"Could not reach the feed via {route}. Check the connection and retry."
        ) from None
    except (ValueError, RecursionError, OverflowError):
        raise _DataError("The market service returned invalid data. Try again later.") from None


def _prices(
    symbol: str, interval: str, now: int, cancelled: Cancelled, *, proxy: bool = False
) -> tuple[dict, list[str]]:
    step = _STEPS[interval]
    end = now - now % step
    path = (
        f"/products/{symbol}-USD/candles?granularity={step}"
        f"&start={_utc(end - _COUNT * step)}&end={_utc(end)}"
    )
    payload = _public_json(_EXCHANGE, path, cancelled, proxy=proxy)
    if not isinstance(payload, list) or len(payload) > 300:
        raise _DataError("The exchange returned an unexpected candle list.")
    rows = []
    for candle in payload:
        if not isinstance(candle, list) or len(candle) != 6:
            raise _DataError("The exchange returned an invalid candle.")
        timestamp, low, high, opening, close, volume = candle
        rows.append(_bar(timestamp, [opening, high, low, close, volume], step, now))
    return _snapshot(symbol, interval, _SOURCE, rows, now)


def _index(cancelled: Cancelled, *, proxy: bool = False) -> dict:
    payload = _public_json(_SENTIMENT, _INDEX_PATH, cancelled, proxy=proxy)
    now = int(time.time())
    items = payload.get("data") if isinstance(payload, dict) else None
    error = _DataError("No valid timestamped index reading was returned.")
    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
        raise error
    item = items[0]
    score, label, stamp = item.get("value"), item.get("value_classification"), item.get("timestamp")
    if (
        type(score) not in (str, int)
        or not re.fullmatch(r"[0-9]{1,3}", str(score))
        or not 0 <= int(score) <= 100
        or label not in ("Extreme Fear", "Fear", "Neutral", "Greed", "Extreme Greed")
        or type(stamp) not in (str, int)
        or not re.fullmatch(r"[0-9]{9,10}", str(stamp))
        or not _SINCE <= int(stamp) <= now
    ):
        raise error
    return {
        "value": int(score),
        "label": label,
        "source": "Alternative.me",
        "asOf": _utc(int(stamp)),
        "stale": now - int(stamp) > 36 * 3600,
    }


def fetch(
    symbols: list[str], interval: str, sentiment: bool, cancelled: Cancelled, *, proxy: bool = False
) -> dict:
    """Read a single public snapshot after the caller confirms market access."""
    validate_request(symbols, interval, sentiment)
    if type(proxy) is not bool:
        raise ValueError("Choose whether to use the system proxy.")
    result = _result()
    now = int(time.time())
    for symbol in symbols:
        if cancelled():
            raise DirectError("Stopped.")
        try:
            snapshot, warnings = _prices(symbol, interval, now, cancelled, proxy=proxy)
            result["snapshots"].append(snapshot)
            result["warnings"].extend(warnings)
        except _DataError as exc:
            result["errors"].append({"symbol": symbol, "message": str(exc)})
    if sentiment:
        if cancelled():
            raise DirectError("Stopped.")
        try:
            result["sentiment"] = _index(cancelled, proxy=proxy)
            if result["sentiment"]["stale"]:
                result["warnings"].append("Alternative.me sentiment is over 36 hours old.")
        except _DataError as exc:
            result["warnings"].append(f"Alternative.me sentiment unavailable. {exc}")
    if cancelled():
        raise DirectError("Stopped.")
    # All pairs use the same cutoff. A batch can finish after the next candle closes.
    step = _STEPS[interval]
    latest_close = int(time.time()) // step * step
    for snapshot in result["snapshots"]:
        if snapshot["candles"][-1]["time"] + step < latest_close:
            snapshot["stale"] = True
            result["warnings"].append(
                f"{snapshot['symbol']} is missing the latest completed candle. Refresh before relying on it."
            )
    return result
