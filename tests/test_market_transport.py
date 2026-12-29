"""Exercise public market routing with synthetic proxy settings and no network."""

import io
import ssl
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

from aether import headlines, market
from aether import market_transport as transport
from aether.app import Workspace
from aether.direct_https import DirectError
from tests.test_market import Response, index, rows


def running():
    return False


class MarketTransportTests(unittest.TestCase):
    def setUp(self):
        self.settings = self.enterContext(
            patch.object(transport, "getproxies", return_value={"https": "http://relay.local:3128"})
        )
        self.direct = self.enterContext(patch.object(market, "DirectHTTPS"))
        self.direct_news = self.enterContext(patch.object(headlines, "DirectHTTPS"))

    def test_direct_by_default_and_requires_an_explicit_boolean(self):
        self.direct.return_value.getresponse.return_value = Response(rows())
        self.direct_news.return_value.getresponse.return_value = Response(b"", 429)
        self.assertTrue(market.fetch(["BTC"], "1h", False, running)["snapshots"])
        with self.assertRaisesRegex(ValueError, "rate limit"):
            headlines.read_headlines(running)
        for option in (1, "true", None):
            with self.assertRaises(ValueError):
                market.fetch(["BTC"], "1h", True, running, proxy=option)
            with self.assertRaises(ValueError):
                headlines.read_headlines(running, proxy=option)
        self.assertEqual(self.direct.call_count, 1)
        self.assertEqual(self.direct_news.call_count, 1)
        self.settings.assert_not_called()

    def test_only_the_selected_public_services_use_the_proxy(self):
        title = (
            b"<item><title>Update</title><pubDate>Mon, 01 Jan 2024 12:00:00 GMT</pubDate></item>"
        )
        feed = b"<rss><channel>" + title + b"</channel></rss>"
        with (
            patch.object(market, "MarketProxyHTTPS") as quotes,
            patch.object(headlines, "MarketProxyHTTPS") as news,
        ):
            quotes.return_value.getresponse.side_effect = [Response(rows()), Response(index())]
            news.return_value.getresponse.return_value = Response(feed)
            result = market.fetch(["BTC"], "1h", True, running, proxy=True)
            self.assertEqual(result["snapshots"][0]["symbol"], "BTC")
            self.assertEqual(result["sentiment"]["value"], 40)
            self.assertEqual(
                [call.args[0] for call in quotes.call_args_list],
                ["api.exchange.coinbase.com", "api.alternative.me"],
            )
            self.assertEqual(
                headlines.read_headlines(running, proxy=True)["items"][0]["title"], "Update"
            )
            self.assertEqual(news.call_args.args[0], "www.coindesk.com")
        self.direct.assert_not_called()
        self.direct_news.assert_not_called()

    def test_desktop_jobs_require_permission_and_opt_in_per_request(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            closing(Workspace(Path(tmp) / "models", data_root=Path(tmp) / "data")) as app,
            patch.object(market, "fetch", return_value={}) as quotes,
            patch.object(headlines, "read_headlines", return_value={}) as news,
        ):
            for action, options, handler in (
                (
                    "market-fetch",
                    {"symbols": ["BTC"], "interval": "1h", "sentiment": False},
                    quotes,
                ),
                ("market-news", {}, news),
            ):
                request = {**options, "confirm": True, "proxy": True}
                app.dispatch("privacy", {"markets": False})
                with self.assertRaises(ValueError):
                    app.dispatch(action, request)
                app.dispatch("privacy", {"markets": True})
                for invalid in (
                    {"proxy": "yes"},
                    {"proxy": 1},
                    {"host": "other.invalid"},
                    {"confirm": False},
                ):
                    with self.assertRaises(ValueError):
                        app.dispatch(action, {**request, **invalid})
                handler.assert_not_called()
                for params, expected in ((request, True), ({**options, "confirm": True}, False)):
                    job = app.dispatch(action, params)
                    app.jobs.get(job["id"]).thread.join(2)
                    status = "market-status" if action == "market-fetch" else "status"
                    self.assertEqual(app.dispatch(status, job)["status"], "done")
                    self.assertIs(handler.call_args.kwargs.get("proxy", False), expected)
            app.dispatch("lock", {"confirm": True})
            with self.assertRaises(ValueError):
                app.dispatch("market-news", {"confirm": True, "proxy": True})
        self.settings.assert_not_called()

    def test_fixed_destination_before_reading_settings_and_cancellation(self):
        deadline = time.monotonic() + 15
        with self.assertRaisesRegex(transport.ProxyError, "Unsupported market service"):
            transport.MarketProxyHTTPS("example.invalid", running, deadline)
        with self.assertRaisesRegex(DirectError, "Stopped"):
            transport.MarketProxyHTTPS(transport.NEWS, lambda: True, deadline)
        with self.assertRaisesRegex(DirectError, "timed out"):
            transport.MarketProxyHTTPS(transport.EXCHANGE, running, time.monotonic() - 1)
        self.settings.assert_not_called()

    def test_supported_system_proxy_settings(self):
        for url, host, port in (
            ("http://relay.example/", "relay.example", 80),
            ("http://localhost:8080", "localhost", 8080),
            ("http://127.0.0.1:3128", "127.0.0.1", 3128),
            ("http://[::1]:8118", "::1", 8118),
        ):
            with self.subTest(url=url):
                self.settings.return_value = {"https": url}
                self.assertEqual(transport._system_proxy(), (host, port))

    def test_missing_and_unsupported_proxies_never_fall_back_or_echo_settings(self):
        for configured in (
            {"http": "http://relay.local"},
            {"https": "socks5://relay.local"},
            {"https": "https://relay.local"},
            {"https": "http://test:private-detail@relay.local:3128"},
            {"https": "http://relay.local:0"},
            {"https": "http://relay.local:65536"},
            {"https": "http://relay.local/private-detail"},
            {"https": "http://relay.local?private-detail"},
            {"https": "http://relay.local#private-detail"},
            {"https": "http://relay.local\n"},
        ):
            self.settings.return_value = configured
            data = market.fetch(["ETH"], "1h", False, running, proxy=True)
            self.assertFalse(data["snapshots"])
            self.assertIn("proxy", data["errors"][0]["message"])
            with self.assertRaises(transport.ProxyError) as caught:
                headlines.read_headlines(running, proxy=True)
            for hidden in ("relay.local", "private-detail"):
                self.assertNotIn(hidden, str(caught.exception))
                self.assertNotIn(hidden, repr(data))
        self.direct.assert_not_called()
        self.direct_news.assert_not_called()

    def test_connect_tunnels_to_verified_origin_before_http_request(self):
        relay = Mock()
        relay.makefile.return_value = io.BytesIO(b"HTTP/1.1 200 OK\r\n\r\n")
        with patch.object(ssl.SSLContext, "wrap_socket", autospec=True) as wrap:
            conn = transport.MarketProxyHTTPS(transport.SENTIMENT, running, time.monotonic() + 15)
            conn._create_connection = Mock(return_value=relay)
            try:
                conn.connect()
                self.assertEqual(conn._create_connection.call_args.args[0], ("relay.local", 3128))
                self.assertTrue(conn._context.check_hostname)
                self.assertEqual(conn._context.verify_mode, ssl.CERT_REQUIRED)
                self.assertEqual(wrap.call_args.kwargs["server_hostname"], transport.SENTIMENT)
                conn.request("GET", market._INDEX_PATH)
                tunnel = relay.sendall.call_args.args[0]
                self.assertTrue(tunnel.startswith(b"CONNECT api.alternative.me:443 HTTP/"))
                self.assertNotIn(b"/fng/", tunnel)
                request = wrap.return_value.sendall.call_args.args[0]
                self.assertIn(b"GET /fng/?limit=1&format=json HTTP/", request)
                self.assertIn(b"Host: api.alternative.me", request)
                self.assertNotIn(b"relay.local", request)
                self.assertNotIn(b"authorization", (tunnel + request).lower())
            finally:
                conn.close()

    def test_proxy_refusal_does_not_repeat_details(self):
        relay = Mock()
        relay.makefile.return_value = io.BytesIO(b"HTTP/1.1 407 private-detail\r\n\r\n")
        conn = transport.MarketProxyHTTPS(transport.NEWS, running, time.monotonic() + 15)
        conn._create_connection = Mock(return_value=relay)
        with self.assertRaises(transport.ProxyError) as caught:
            conn.connect()
        self.assertNotIn("private-detail", str(caught.exception))
        self.assertNotIn("relay.local", str(caught.exception))
        conn._create_connection.assert_called_once()
        self.assertIsNone(conn.sock)


if __name__ == "__main__":
    unittest.main()
