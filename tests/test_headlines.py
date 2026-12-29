"""Fixed-source RSS headlines, with no live publisher requests."""

from __future__ import annotations

import io
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock, patch

from aether import headlines
from aether.app import Workspace

_TITLE = "<item><title>New research &amp; data</title><pubDate>Mon, 19 Jan 2026 08:30:00 -0500</pubDate></item>"


def feed(text=_TITLE):
    return f'<rss version="2.0"><channel><title>Source</title>{text}</channel></rss>'.encode()


class HeadlineChecks(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 19, 14, 0, tzinfo=UTC).timestamp()
        self.enterContext(patch.object(headlines.time, "time", return_value=self.now))

    def test_only_dated_title_and_time_are_used(self):
        announcements = feed(_TITLE + "<item><title>Missing date</title></item>")
        data = headlines.parse_headlines(announcements)
        self.assertEqual(
            data["items"], [{"date": "2026-01-19 13:30 UTC", "title": "New research & data"}]
        )
        self.assertEqual(len(headlines.parse_headlines(feed(_TITLE * 30))["items"]), 20)

    def test_scheduled_dates_excluded_and_latest_items_take_priority(self):
        now = "<item><title><![CDATA[New item]]></title><pubDate>Mon, 19 Jan 2026 14:00:00 GMT</pubDate></item>"
        later = "<item><title>Scheduled</title><pubDate>Mon, 19 Jan 2026 14:00:01 +0000</pubDate></item>"
        recent = (
            "<item><title>Earlier</title><pubDate>Mon, 19 Jan 2026 13:59:00 -0000</pubDate></item>"
        )
        result = headlines.parse_headlines(feed(later + _TITLE * 21 + recent + now))
        self.assertEqual(len(result["items"]), 20)
        self.assertEqual(result["items"][0], {"title": "New item", "date": "2026-01-19 14:00 UTC"})
        self.assertEqual(result["items"][1], {"title": "Earlier", "date": "2026-01-19 13:59 UTC"})
        self.assertNotIn("Scheduled", repr(result))
        with self.assertRaisesRegex(ValueError, "device clock"):
            headlines.parse_headlines(feed(later))

    def test_incomplete_response_cannot_be_displayed_as_current(self):
        conn = Mock()
        response = conn.getresponse.return_value
        response.status = 200
        headers = {"Content-Length": str(len(feed()) + 10)}
        response.getheader.side_effect = headers.get
        response.read1.side_effect = io.BytesIO(feed()).read1
        with patch.object(headlines, "DirectHTTPS", return_value=conn):
            with self.assertRaisesRegex(ValueError, "Incomplete CoinDesk feed"):
                headlines.read_headlines(lambda: False)
        conn.close.assert_called_once()

    def test_unsupported_inputs(self):
        for invalid in (
            b"not XML",
            b"",
            feed(""),
            b"<!DOCTYPE rss>" + feed(),
            b"x" * (2**21 + 1),
            feed("<node>" * 40 + "</node>" * 40 + _TITLE),
        ):
            with self.subTest(length=len(invalid)), self.assertRaises(ValueError):
                headlines.parse_headlines(invalid)

    def test_transport_only_visits_the_selected_source(self):
        conn = Mock()
        response = conn.getresponse.return_value
        response.status = 200
        response.getheader.side_effect = lambda k, d=None: d
        response.read1.side_effect = io.BytesIO(feed()).read1
        with patch.object(headlines, "DirectHTTPS", return_value=conn) as create:
            self.assertEqual(
                headlines.read_headlines(lambda: False), headlines.parse_headlines(feed())
            )
            self.assertEqual(create.call_args.args[0], "www.coindesk.com")
            self.assertEqual(conn.request.call_args.args, ("GET", "/arc/outboundfeeds/rss/"))
            headers = conn.request.call_args.kwargs["headers"]
            self.assertEqual(
                set(headers), {"Accept", "Accept-Encoding", "User-Agent", "Connection"}
            )
            conn.close.assert_called_once()
            response.status = 302
            with self.assertRaises(ValueError):
                headlines.read_headlines(lambda: False)
            self.assertEqual(conn.request.call_count, 2)
            with self.assertRaisesRegex(ValueError, "Stopped"):
                headlines.read_headlines(lambda: True)
            self.assertEqual(conn.request.call_count, 2)
            self.assertEqual(conn.close.call_count, 3)

    def test_permission_confirmation_and_session_lock(self):
        with tempfile.TemporaryDirectory() as t, patch.object(headlines, "read_headlines") as read:
            app = Workspace(Path(t) / "models", data_root=Path(t) / "data")
            try:
                with self.assertRaises(ValueError):
                    app.dispatch("market-news", {"confirm": True})
                app.dispatch("privacy", {"markets": True})
                for data in ({}, {"confirm": 1}, {"confirm": True, "path": "unexpected"}):
                    with self.assertRaises(ValueError):
                        app.dispatch("market-news", data)
                app.dispatch("lock", {"confirm": True})
                with self.assertRaises(ValueError):
                    app.dispatch("market-news", {"confirm": True})
                read.assert_not_called()
            finally:
                app.close()


if __name__ == "__main__":
    unittest.main()
