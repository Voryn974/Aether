"""Deterministic, synthetic inbox fixtures. These tests never make a network connection."""

import base64
import io
import json
import socket
import ssl
import time
import unittest
from unittest.mock import MagicMock, patch

from aether import direct_https
from aether import inbox_remote as inbox

_TOKEN = "synthetic-access"
_CHANNEL = "123456789012345678"


class Response(io.BytesIO):
    def __init__(self, body, status=200, **headers):
        self.status = status
        self.headers = {"Content-Type": "application/json; charset=utf-8", **headers}
        super().__init__(body if isinstance(body, bytes) else json.dumps(body).encode("utf-8"))

    def getheader(self, name, default=None):
        return self.headers.get(name, default)


class InboxTests(unittest.TestCase):
    def setUp(self):
        direct = patch.object(inbox, "_DirectHTTPS")
        self.connection = direct.start()
        self.addCleanup(direct.stop)
        self.client = self.connection.return_value

    def fetch(self, name, *responses, channel="", limit=10, cancelled=lambda: False):
        self.client.getresponse.side_effect = responses
        return inbox.fetch_messages(name, _TOKEN, channel, limit, cancelled)

    def test_client_checks_inputs_without_connecting(self):
        for service, channel in (
            ("gmail", ""),
            ("outlook", ""),
            ("slack", "C12345678"),
            ("discord", _CHANNEL),
        ):
            self.assertIsNone(inbox.validate_connection(service, _TOKEN, channel, 30))
        for service, token, channel, limit in (
            ("other", _TOKEN, "", 1),
            (None, _TOKEN, "", 1),
            ("gmail", _TOKEN, "more", 1),
            ("outlook", _TOKEN, None, 1),
            ("gmail", "", "", 1),
            ("gmail", "Bearer " + _TOKEN, "", 1),
            ("gmail", _TOKEN + "\r\n", "", 1),
            ("gmail", _TOKEN, "", False),
            ("gmail", _TOKEN, "", 31),
            ("gmail", _TOKEN, "", 0),
            ("slack", _TOKEN, "#general", 10),
            ("slack", _TOKEN, "D12345678", 10),
            ("discord", _TOKEN, "wrong", 10),
            ("discord", _TOKEN, _CHANNEL + " ", 10),
        ):
            with self.subTest(service=service, channel=channel, limit=limit):
                with self.assertRaises(ValueError):
                    inbox.fetch_messages(service, token, channel, limit, lambda: False)
        self.connection.assert_not_called()

    def test_gmail_inbox_then_matching_plaintext_part_only(self):
        def plain(text, **extra):
            data = base64.urlsafe_b64encode(text.encode("utf-8")).decode().rstrip("=")
            return {"mimeType": "text/plain", "body": {"data": data}, **extra}

        listing = {
            "messages": [{"id": "a1"}, {"id": "a1"}, {"id": "a2"}, {"id": "a3/path"}],
            "nextPageToken": "unused",
        }
        first = {
            "id": "a1",
            "internalDate": "1704067200000",
            "snippet": "ignored",
            "payload": {
                "mimeType": "multipart/mixed",
                "headers": [
                    {"name": "From", "value": "Sample <sample@example.invalid>"},
                    {"name": "Subject", "value": "Hi\r\nthere"},
                ],
                "parts": [
                    plain("Private file", filename="notes.txt"),
                    plain(
                        "Private attachment",
                        headers=[{"name": "Content-Disposition", "value": "attachment"}],
                    ),
                    {
                        "mimeType": "multipart/alternative",
                        "parts": [
                            {"mimeType": "text/html", "body": {"data": "ignored"}},
                            plain("Plain text café.\r\nSecond line.\u202e"),
                        ],
                    },
                ],
            },
        }
        second = {"id": "a2", "payload": {"mimeType": "text/html"}, "snippet": "One &amp; two"}
        result = self.fetch("gmail", Response(listing), Response(first), Response(second))
        self.assertEqual(len(result["messages"]), 2)
        self.assertEqual(
            result["messages"][0],
            {
                "id": "a1",
                "source": "Gmail",
                "sender": "Sample <sample@example.invalid>",
                "subject": "Hi there",
                "date": "2024-01-01T00:00:00+00:00",
                "text": "Plain text café.\nSecond line.",
            },
        )
        self.assertEqual(result["messages"][1]["text"], "One & two")
        self.assertIn("preview", " ".join(result["warnings"]))
        self.assertEqual(self.connection.call_count, 3)
        paths = [entry.args[1] for entry in self.client.request.call_args_list]
        self.assertIn("labelIds=INBOX", paths[0])
        self.assertIn("maxResults=10", paths[0])
        self.assertTrue(paths[1].endswith("/a1?format=full"))
        self.assertTrue(paths[2].endswith("/a2?format=full"))
        for call in self.client.request.call_args_list:
            self.assertEqual(call.args[0], "GET")
            self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer " + _TOKEN)
            self.assertNotIn(_TOKEN, call.args[1])
        self.assertNotIn(_TOKEN, repr(result))

    def test_gmail_skips_removed_large_and_mismatched_messages(self):
        listing = Response({"messages": [{"id": key} for key in ("1", "2", "3")]})
        result = self.fetch(
            "gmail",
            listing,
            Response({}, 404),
            Response(b"", **{"Content-Length": str(inbox._BODY_LIMIT + 1)}),
            Response({"id": "4", "snippet": "Wrong message"}),
        )
        self.assertFalse(result["messages"])
        self.assertTrue(result["warnings"])
        self.assertEqual(self.fetch("gmail", Response({}))["messages"], [])

    def test_outlook_uses_text_immutable_ids_and_never_follows_next_link(self):
        first = {
            "id": "first==",
            "from": {"emailAddress": {"name": "Sample", "address": "person@example.invalid"}},
            "subject": "Session plan",
            "receivedDateTime": "2025-02-02T11:30:00+02:00",
            "body": {"contentType": "Text", "content": "Body\r\n" + "a" * 16001},
            "bodyPreview": "other",
        }
        second = {
            "id": "second",
            "body": {"contentType": "html", "content": "Never use HTML"},
            "bodyPreview": "Preview",
        }
        result = self.fetch(
            "outlook", Response({"value": [first, second, first], "@odata.nextLink": "unused"})
        )
        self.assertEqual(len(result["messages"]), 2)
        msg, preview = result["messages"]
        self.assertEqual(msg["sender"], "person@example.invalid")
        self.assertEqual(msg["date"], "2025-02-02T09:30:00+00:00")
        self.assertEqual(msg["text"], "Body\n" + "a" * 15995)
        self.assertEqual(preview["text"], "Preview")
        self.assertIn("16,000", " ".join(result["warnings"]))
        self.assertEqual(self.connection.call_count, 1)
        call = self.client.request.call_args
        self.assertIn("mailFolders/inbox/messages", call.args[1])
        self.assertIn('outlook.body-content-type="text"', call.kwargs["headers"]["Prefer"])
        self.assertIn('IdType="ImmutableId"', call.kwargs["headers"]["Prefer"])

    def test_slack_limit_channel_id_dedup_and_error_redaction(self):
        row = {"type": "message", "user": "U12345", "ts": "1704067200.010000", "text": "Hello"}
        result = self.fetch(
            "slack", Response({"ok": True, "messages": [row, row]}), channel="C12345678", limit=30
        )
        self.assertEqual(len(result["messages"]), 1)
        self.assertEqual(result["messages"][0]["id"], "C12345678:1704067200.010000")
        self.assertTrue(result["warnings"])
        self.assertEqual(
            self.client.request.call_args.args,
            ("GET", "/api/conversations.history?channel=C12345678&limit=15"),
        )
        with self.assertRaises(ValueError) as caught:
            self.fetch("slack", Response({"ok": False, "error": _TOKEN}), channel="G12345678")
        self.assertNotIn(_TOKEN, str(caught.exception))

    def test_discord_bot_only_and_empty_content_notice(self):
        row = {
            "id": "234567890123456789",
            "channel_id": _CHANNEL,
            "author": {"username": "Author"},
            "content": "Text",
            "timestamp": "2025-02-02T09:30:00Z",
        }
        result = self.fetch(
            "discord",
            Response(
                [
                    row,
                    {**row, "channel_id": "other"},
                    {**row, "id": "334567890123456789", "content": ""},
                ]
            ),
            channel=_CHANNEL,
        )
        self.assertEqual(len(result["messages"]), 1)
        self.assertEqual(result["messages"][0]["sender"], "Author")
        self.assertIn("Message Content", " ".join(result["warnings"]))
        call = self.client.request.call_args
        self.assertEqual(call.args, ("GET", f"/api/v10/channels/{_CHANNEL}/messages?limit=10"))
        self.assertEqual(call.kwargs["headers"]["Authorization"], "Bot " + _TOKEN)

    def test_rejected_response_does_not_echo_headers_body_or_token(self):
        for response in (
            Response({"error": _TOKEN}, status=302, Location="https://example.invalid"),
            Response({"error": _TOKEN}, status=403),
            Response({"error": _TOKEN}, status=429),
            Response({"error": _TOKEN}, status=503),
            Response(b"invalid " + _TOKEN.encode()),
            Response(b"[]", **{"Content-Length": "12"}),
            Response({}, **{"Content-Encoding": "gzip"}),
            Response({}, **{"Content-Type": "text/html"}),
            Response(b"x" * (inbox._BODY_LIMIT + 1)),
            Response(b"["),
        ):
            before = self.client.request.call_count
            with self.assertRaises(ValueError) as caught:
                self.fetch("outlook", response)
            self.assertNotIn(_TOKEN, str(caught.exception))
            self.assertEqual(self.client.request.call_count, before + 1)
            self.assertTrue(response.closed)
        self.client.connect.side_effect = OSError(_TOKEN)
        with self.assertRaises(ValueError) as caught:
            self.fetch("gmail")
        self.assertNotIn(_TOKEN, str(caught.exception))

    def test_cancellation_before_connect_before_send_and_during_gmail(self):
        with self.assertRaisesRegex(ValueError, "Stopped"):
            self.fetch("gmail", cancelled=lambda: True)
        self.connection.assert_not_called()
        with self.assertRaisesRegex(ValueError, "Stopped"):
            self.fetch("outlook", cancelled=lambda: self.client.connect.called)
        self.client.request.assert_not_called()
        with self.assertRaisesRegex(ValueError, "Stopped"):
            self.fetch(
                "gmail",
                Response({"messages": [{"id": "aa"}]}),
                cancelled=lambda: self.client.getresponse.called,
            )
        self.assertEqual(self.client.request.call_count, 1)

    def test_strict_service_paths_and_auth_schemes(self):
        for host, path, auth in (
            ("example.invalid", inbox._GMAIL_LIST + "1", "Bearer "),
            (inbox._GOOGLE, "/gmail/v1/users/me/other", "Bearer "),
            (inbox._GOOGLE, inbox._GMAIL_LIST + "1&extra=yes", "Bearer "),
            (inbox._GOOGLE, inbox._GMAIL_LIST + "1", "Bot "),
            (inbox._SLACK, inbox._SLACK_HISTORY + "C12345678&limit=16", "Bearer "),
            (
                inbox._TWILIO,
                "/2010-04-01/Accounts/AC" + "a" * 32 + "/Messages.json?PageSize=31",
                "Basic ",
            ),
        ):
            with self.assertRaises(ValueError):
                inbox._get(host, path, auth + _TOKEN, lambda: False)
        self.connection.assert_not_called()
        base = "/2010-04-01/Accounts/AC" + "a" * 32 + "/Messages.json?PageSize=30"
        for suffix in ("", "&To=%2B12025550100", "&To=whatsapp%3A%2B12025550100"):
            self.client.getresponse.return_value = Response({"messages": []})
            result = inbox._get(inbox._TWILIO, base + suffix, "Basic " + _TOKEN, lambda: False)
            self.assertEqual(result, {"messages": []})


class DirectTransportTests(unittest.TestCase):
    def test_tls_context_and_private_address_filter(self):
        conn = direct_https.DirectHTTPS(inbox._GOOGLE, lambda: False, time.monotonic() + 20)
        self.assertTrue(conn._context.check_hostname)
        self.assertEqual(conn._context.verify_mode, ssl.CERT_REQUIRED)
        self.assertEqual(conn.port, 443)
        for address in (
            "127.0.0.1",
            "192.168.0.1",
            "169.254.1.1",
            "100.64.0.2",
            "224.0.0.2",
            "::1",
            "::",
            "fe80::1",
            "fc00::1",
            "ff02::1",
            "::ffff:127.0.0.1",
        ):
            self.assertFalse(direct_https._public_address(address), address)

    def test_one_resolution_and_tls_for_fixed_host(self):
        replies = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
        ]
        with (
            patch.object(socket, "getaddrinfo", return_value=replies) as resolve,
            patch.object(socket, "socket") as create,
        ):
            conn = direct_https.DirectHTTPS(inbox._GRAPH, lambda: False, time.monotonic() + 20)
            create.return_value.__enter__.return_value = create.return_value
            conn._context = MagicMock()
            conn.connect()
            resolve.assert_called_once_with(inbox._GRAPH, 443, type=socket.SOCK_STREAM)
            create.assert_called_once()
            create.return_value.connect.assert_called_once_with(("8.8.8.8", 443))
            conn._context.wrap_socket.assert_called_once_with(
                create.return_value, server_hostname=inbox._GRAPH
            )
            conn.close()


if __name__ == "__main__":
    unittest.main()
