"""Market reads use simulated public responses only. No live prices or accounts."""

import io
import json
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from aether import market
from aether.app import Workspace

_HOUR = 3600
_DAY = 86400
_END = 1735689600  # 2025-01-01 00:00 UTC
_NOW = _END + 123
_HEADER = "time,open,high,low,close,volume"


def rows(count=90, step=_HOUR, end=_END):
    # Exchange order is time, low, high, open, close, volume.
    result = [[end - (i + 1) * step, 90, 110, 95, 100, 10] for i in range(count)]
    result[0][4:] = [105, 30]
    return result


def csv_text(data, time_string=str):
    return (
        _HEADER
        + "\n"
        + "\n".join(
            f"{time_string(t)},{opening},{high},{low},{closing},{volume}"
            for t, low, high, opening, closing, volume in data
        )
    )


def index(value="40", label="Fear", stamp=_END):
    return {"data": [{"timestamp": str(stamp), "value": value, "value_classification": label}]}


class Response(io.BytesIO):
    def __init__(self, body, status=200, **headers):
        self.status = status
        self.headers = {"Content-Type": "application/json; charset=utf-8", **headers}
        super().__init__(body if isinstance(body, bytes) else json.dumps(body).encode())

    def getheader(self, name, default=None):
        return self.headers.get(name, default)


class MarketTests(unittest.TestCase):
    def setUp(self):
        fake = patch.object(market, "DirectHTTPS")
        clock = patch.object(market.time, "time", return_value=_NOW)
        self.connection = fake.start()
        self.client = self.connection.return_value
        clock.start()
        self.addCleanup(fake.stop)
        self.addCleanup(clock.stop)

    def fetch(
        self, *responses, symbols=None, interval="1h", sentiment=False, cancelled=lambda: False
    ):
        self.client.getresponse.side_effect = responses
        return market.fetch(symbols or ["BTC"], interval, sentiment, cancelled)

    def test_request_checks_before_network(self):
        self.assertIsNone(market.validate_request(["ETH", "SOL"], "1d", False))
        for symbols, interval, sentiment in [
            ([], "1h", True),
            (["ETH", "ETH"], "1d", True),
            (None, "1d", False),
            (list(market.SYMBOLS[:7]), "1d", False),
            (["BTC-USD"], "1d", False),
            (["other"], "1h", False),
            (["BTC"], "1m", False),
            (["BTC"], "1d", 1),
            (["BTC", {}], "1h", False),
            (["BTC"], [], "False"),
        ]:
            with self.subTest(symbols=symbols, interval=interval):
                with self.assertRaises(ValueError):
                    market.fetch(symbols, interval, sentiment, lambda: False)
        with self.assertRaises(ValueError):
            market._public_json("other.invalid", market._INDEX_PATH, lambda: False)
        with self.assertRaises(ValueError):
            market._public_json(market._EXCHANGE, "/products/X-USD/candles", lambda: False)
        self.connection.assert_not_called()

    def test_market_permission_is_separate_and_requires_confirmation(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            closing(Workspace(Path(tmp) / "models", data_root=Path(tmp) / "data")) as app,
        ):
            request = {"symbols": ["BTC"], "interval": "1h", "sentiment": False, "confirm": True}
            self.assertFalse(app.dispatch("state", {})["markets"])
            self.assertTrue(
                app.dispatch("market-sample", {"symbol": "BTC", "interval": "1h"})["snapshots"][0][
                    "synthetic"
                ]
            )
            app.dispatch("privacy", {"cloud": True})
            with self.assertRaises(ValueError):
                app.dispatch("market-fetch", request)
            app.dispatch("privacy", {"cloud": False, "markets": True})
            with self.assertRaises(ValueError):
                app.dispatch("market-fetch", {**request, "confirm": False})
            self.connection.assert_not_called()
            self.client.getresponse.return_value = Response(rows())
            job = app.dispatch("market-fetch", request)
            app.jobs.get(job["id"]).thread.join(2)
            state = app.dispatch("market-status", job)
            self.assertEqual(state["status"], "done")
            self.assertEqual(state["result"]["snapshots"][0]["close"], 105)
            app.dispatch("lock", {"confirm": True})
            with self.assertRaises(ValueError):
                app.dispatch("privacy", {"markets": True})
            with self.assertRaises(ValueError):
                app.dispatch("market-fetch", request)
            self.assertEqual(self.connection.call_count, 1)

    def test_completed_prices_sorted_and_comparisons(self):
        live = [[_END, 1, 300, 2, 299, 4999], *rows()]
        result = self.fetch(Response(live))
        self.assertFalse(result["errors"])
        self.assertIsNone(result["sentiment"])
        chart = result["snapshots"][0]
        self.assertEqual(chart["pair"], "BTC-USD")
        self.assertEqual(chart["source"], "Coinbase Exchange")
        self.assertFalse(chart["stale"] or chart["synthetic"])
        self.assertEqual(chart["asOf"], "2025-01-01T00:00:00Z")
        self.assertEqual(len(chart["candles"]), 90)
        self.assertEqual(chart["candles"][0]["time"], _END - 90 * _HOUR)
        self.assertEqual(
            chart["candles"][-1],
            {"time": _END - _HOUR, "low": 90, "high": 110, "open": 95, "close": 105, "volume": 30},
        )
        self.assertEqual(chart["close"], 105)
        self.assertEqual(chart["volumeRatio"], 3)
        self.assertAlmostEqual(chart["changePct"], 5)
        self.assertEqual(self.connection.call_args.args[0], "api.exchange.coinbase.com")
        call = self.client.request.call_args
        self.assertEqual(
            call.args,
            (
                "GET",
                "/products/BTC-USD/candles?granularity=3600&start=2024-12-28T06:00:00Z&end=2025-01-01T00:00:00Z",
            ),
        )
        self.assertNotIn("Authorization", call.kwargs["headers"])
        self.assertNotIn("Cookie", call.kwargs["headers"])
        self.client.close.assert_called_once()

    def test_symbol_failure_does_not_discard_other_data_or_expose_service_text(self):
        result = self.fetch(
            Response({"error": "remote private detail"}, status=429),
            Response(rows(step=_DAY, end=_END - _DAY)),
            Response(index(stamp=_END - 2 * _DAY)),
            symbols=["BTC", "SOL"],
            interval="1d",
            sentiment=True,
        )
        self.assertEqual(result["errors"][0]["symbol"], "BTC")
        self.assertEqual(result["snapshots"][0]["symbol"], "SOL")
        self.assertTrue(result["snapshots"][0]["stale"])
        self.assertNotIn("remote private detail", repr(result))
        self.assertEqual(
            result["sentiment"],
            {
                "value": 40,
                "label": "Fear",
                "source": "Alternative.me",
                "asOf": "2024-12-30T00:00:00Z",
                "stale": True,
            },
        )
        self.assertEqual(self.connection.call_count, 3)
        self.assertEqual(self.connection.call_args.args[0], "api.alternative.me")
        self.assertEqual(self.client.request.call_args.args, ("GET", "/fng/?limit=1&format=json"))
        self.assertIn("granularity=86400", self.client.request.call_args_list[1].args[1])

    def test_gaps_and_zero_volume_do_not_fabricate_ratios(self):
        missing = rows()
        missing.pop(1)
        result = self.fetch(Response(missing))
        self.assertIsNone(result["snapshots"][0]["volumeRatio"])
        self.assertIsNone(result["snapshots"][0]["changePct"])
        self.assertTrue(result["warnings"])
        flat = rows()
        for item in flat[1:21]:
            item[5] = 0
        self.assertIsNone(self.fetch(Response(flat))["snapshots"][0]["volumeRatio"])

    def test_interval_closing_during_refresh_marks_whole_watchlist_stale(self):
        def cross_hour():
            market.time.time.return_value = _END + _HOUR + 2

        self.client.connect.side_effect = cross_hour
        data = self.fetch(
            Response(rows()),
            Response(rows()),
            Response(index(stamp=_END + _HOUR)),
            symbols=["BTC", "ETH"],
            sentiment=True,
        )
        self.assertEqual(len(data["snapshots"]), 2)
        for item in data["snapshots"]:
            self.assertTrue(item["stale"])
            self.assertEqual(item["asOf"], "2025-01-01T00:00:00Z")
        self.assertEqual(len(data["warnings"]), 2)
        self.assertEqual(data["sentiment"]["asOf"], "2025-01-01T01:00:00Z")
        # Both requests share the original UTC cutoff without retrying.
        for call in self.client.request.call_args_list[:2]:
            self.assertTrue(call.args[1].endswith("end=2025-01-01T00:00:00Z"))

    def test_old_sentiment_is_labelled_without_invalidating_current_prices(self):
        data = self.fetch(Response(rows()), Response(index(stamp=_END - 2 * _DAY)), sentiment=True)
        self.assertTrue(data["sentiment"]["stale"])
        self.assertFalse(data["snapshots"][0]["stale"])
        self.assertIn("36 hours", data["warnings"][0])

    def test_bad_sentiment_does_not_affect_prices(self):
        for payload in (
            index(value="101"),
            index(label="Remote label"),
            index(stamp=_NOW + 1),
            {"data": []},
            None,
        ):
            result = self.fetch(Response(rows()), Response(payload), sentiment=True)
            self.assertTrue(result["snapshots"])
            self.assertIsNone(result["sentiment"])
            self.assertTrue(result["warnings"])
            self.assertNotIn("Remote label", repr(result))

    def test_invalid_price_payloads_are_isolated(self):
        for change in (
            [_NOW + _HOUR, 90, 110, 95, 100, 20],
            [_END - 1, 90, 110, 95, 100, 20],
            [_END - 2 * _HOUR, 90, 110, 95, 100, 20],  # Duplicate
            [_END - _HOUR, 96, 110, 95, 100, 20],
            [_END - _HOUR, 90, 99, 95, 100, 20],
            [_END - _HOUR, 90, 110, 95, 100, -1],
            [_END - _HOUR, 90, 110, 95, None, 20],
            [_END - _HOUR, 90, 110, 95, True, 20],
            [_END - _HOUR, 90, 110, 95, float("nan"), 20],
            ["untrusted", 1, 2],
        ):
            result = self.fetch(Response([change, *rows()[1:]]))
            self.assertTrue(result["errors"])
            self.assertFalse(result["snapshots"])
        self.assertTrue(self.fetch(Response(rows(49)))["errors"])

    def test_no_redirects_retries_provider_error_text_or_oversized_results(self):
        for response in (
            Response({}, 302, Location="https://example.invalid"),
            Response({}, **{"Content-Encoding": "gzip"}),
            Response({}, **{"Content-Type": "text/html"}),
            Response({}, **{"Content-Length": "9999999"}),
            Response({}, **{"Content-Length": "12"}),
            Response(b"invalid remote detail"),
            Response(b" " * (128 * 1024 + 1)),
        ):
            start = self.client.request.call_count
            result = self.fetch(response)
            self.assertEqual(self.client.request.call_count, start + 1)
            self.assertTrue(response.closed)
            self.assertTrue(result["errors"])
            self.assertNotIn("remote detail", repr(result))
        self.client.connect.side_effect = OSError("private local detail")
        result = self.fetch()
        self.assertNotIn("private local detail", repr(result))

    def test_cancellation_before_and_between_requests(self):
        with self.assertRaisesRegex(ValueError, "Stopped"):
            self.fetch(cancelled=lambda: True)
        self.connection.assert_not_called()
        with self.assertRaisesRegex(ValueError, "Stopped"):
            self.fetch(
                Response(rows()),
                symbols=["BTC", "ETH"],
                sentiment=True,
                cancelled=lambda: self.client.close.called,
            )
        self.assertEqual(self.client.request.call_count, 1)

    def test_offline_csv_and_explicitly_generated_values(self):
        dates = lambda stamp: datetime.fromtimestamp(stamp, UTC).date().isoformat()
        raw = "\ufeff" + csv_text(rows(100, step=_DAY), dates)
        result = market.parse_csv("ETH", "1d", raw)
        chart = result["snapshots"][0]
        self.assertEqual(chart["source"], "Imported CSV")
        self.assertEqual(len(chart["candles"]), 90)
        self.assertEqual(chart["volumeRatio"], 3)
        self.assertTrue(result["warnings"])
        complete = rows(21)
        current = rows(1, end=_END + _HOUR)
        result = market.parse_csv(
            "BTC",
            "1h",
            csv_text(current + complete, lambda t: datetime.fromtimestamp(t, UTC).isoformat()),
        )
        self.assertEqual(len(result["snapshots"][0]["candles"]), 21)
        self.assertTrue(result["warnings"])
        for symbol in market.SYMBOLS:
            data = market.sample(symbol, "1h")
            self.assertEqual(data, market.sample(symbol, "1h"))
            self.assertTrue(data["snapshots"][0]["synthetic"])
            self.assertEqual(data["snapshots"][0]["source"], "Synthetic example")
            self.assertEqual(len(data["snapshots"][0]["candles"]), 90)
        self.connection.assert_not_called()

    def test_invalid_csv_never_echoes_source_text(self):
        raw = csv_text(rows(21))
        for text in (
            "",
            None,
            "ā" * 40000,
            raw.replace(_HEADER, "private detail"),
            csv_text(rows(20)),
            csv_text(rows(301)),
            raw.replace(",95,", ",private detail,"),
            raw.replace(",95,", ",=private detail,"),
            raw.replace(",95,", ",NaN,"),
            raw.replace(",95,", ",1e-50,"),
            raw.replace(",95,", ",99,99,"),
            raw.replace(",95,", ',"private detail\nx",'),
            raw.replace(str(_END - _HOUR), str(_END + _HOUR)),
            raw.replace(str(_END - _HOUR), "2025-02-31T10:00Z"),
        ):
            with self.assertRaises(ValueError) as caught:
                market.parse_csv("SOL", "1h", text)
            self.assertNotIn("private detail", str(caught.exception))
        self.connection.assert_not_called()


if __name__ == "__main__":
    unittest.main()
