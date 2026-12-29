"""Synthetic provider responses only. No Twilio accounts or network access."""

import base64
import json
import unittest
from unittest.mock import Mock, patch

from aether.inbox_twilio import fetch_twilio, validate_twilio

_ACCOUNT = "AC" + "a" * 32
_KEY = "SK" + "b" * 32 + ":" + "synthetic" * 4
_TO = "+12025550100"
_FROM = "+12025550101"


def _row(index=1, *, sms=False, **fields):
    prefix = "" if sms else "whatsapp:"
    return {
        "account_sid": _ACCOUNT,
        "sid": f"SM{index:032x}",
        "from": prefix + _FROM,
        "to": prefix + _TO,
        "body": "Sample text",
        "direction": "inbound",
        "status": "received",
        "date_sent": "Wed, 15 May 2024 14:03:07 +0200",
        "num_media": "0",
        **fields,
    }


class TwilioTests(unittest.TestCase):
    def setUp(self):
        helper = patch("aether.inbox_twilio._get")
        self.get = helper.start()
        self.addCleanup(helper.stop)
        self.cancelled = Mock(return_value=False)

    def fetch(self, rows, service="whatsapp", channel=_ACCOUNT, limit=30):
        self.get.return_value = {
            "messages": rows,
            "next_page_uri": "https://example.invalid/ignored",
        }
        return fetch_twilio(service, _KEY, channel, limit, self.cancelled)

    def test_offline_validation_and_fixed_get(self):
        channel = f"{_ACCOUNT} {_TO}"
        self.assertIsNone(validate_twilio("whatsapp", _KEY, channel, 1))
        self.get.assert_not_called()
        result = self.fetch(
            [_row(uri="ignored", subresource_uris={"media": "ignored"})], channel=channel, limit=1
        )
        self.get.assert_called_once_with(
            "api.twilio.com",
            f"/2010-04-01/Accounts/{_ACCOUNT}/Messages.json?PageSize=1&To=whatsapp%3A%2B12025550100",
            "Basic " + base64.b64encode(_KEY.encode("ascii")).decode("ascii"),
            self.cancelled,
        )
        self.assertEqual(
            result,
            {
                "messages": [
                    {
                        "id": "SM" + "0" * 31 + "1",
                        "source": "WhatsApp Business",
                        "date": "2024-05-15T12:03:07+00:00",
                        "sender": _FROM,
                        "subject": "",
                        "text": "Sample text",
                    }
                ],
                "warnings": [],
            },
        )
        self.assertNotIn(_KEY, repr(result))
        self.assertNotIn(_ACCOUNT, repr(result))
        self.assertNotIn(_TO, repr(result))

    def test_optional_number_is_enforced_locally_for_both_services(self):
        for service, prefix in (("sms", ""), ("whatsapp", "whatsapp:")):
            with self.subTest(service=service):
                rows = [
                    _row(1, sms=not prefix, to=prefix + "+12025550102", body="Excluded"),
                    _row(2, sms=not prefix, body="Included"),
                ]
                result = self.fetch(rows, service, f"{_ACCOUNT} {_TO}")
                self.assertEqual([m["text"] for m in result["messages"]], ["Included"])
                if service == "sms":
                    self.assertTrue(self.get.call_args.args[1].endswith("&To=%2B12025550100"))
                self.assertEqual(len(self.fetch(rows, service)["messages"]), 2)
                self.assertEqual(
                    self.get.call_args.args[1],
                    f"/2010-04-01/Accounts/{_ACCOUNT}/Messages.json?PageSize=30",
                )

    def test_inbound_channel_account_and_deduplication(self):
        rows = [
            _row(1, sms=True, body="First"),
            _row(2, body="Second"),
            _row(2, body="Duplicate"),
            _row(3, direction="outbound-api"),
            _row(4, sms=True, direction="outbound-reply"),
            _row(5, account_sid="AC" + "c" * 32),
            _row(6, **{"from": _FROM}),
            _row(7, to=_TO),
            _row(8, **{"from": "rcs:sender", "to": "rcs:recipient"}),
            _row(9, sms=True, sid="MM" + "a" * 32),
            _row(10, sms=True, num_media="1"),
            _row(11, sms=True, **{"from": "12345"}, body="Short code"),
            _row(12, sid="MM" + "b" * 32, num_media="1", body="Caption"),
            _row(13, num_media="1", body=None),
        ]
        whatsapp = self.fetch(rows)["messages"]
        sms = self.fetch(rows, "sms")["messages"]
        self.assertEqual([m["text"] for m in whatsapp], ["Second", "Caption"])
        self.assertEqual([m["text"] for m in sms], ["First", "Short code"])
        self.assertEqual({m["source"] for m in sms}, {"SMS"})
        self.assertEqual({m["source"] for m in whatsapp}, {"WhatsApp Business"})

    def test_strict_validation_precedes_all_requests_and_never_echoes_input(self):
        invalid = {
            0: [[], 1, "mms", "WhatsApp", None],
            1: [
                None,
                [],
                _ACCOUNT + ":" + "synthetic" * 3,
                _KEY + "\r\n",
                _KEY + ":extra",
                _KEY + " ",
                "SK" + "b" * 32 + ":short",
                _KEY + "a" * 129,
                "SK" + "x" * 32 + ":synthetic" * 4,
            ],
            2: [
                _ACCOUNT + "\n",
                "AC" + "g" * 32,
                _ACCOUNT + "/messages",
                _ACCOUNT + " " + _TO + "&To=other",
                _ACCOUNT + " whatsapp:" + _TO,
                _ACCOUNT + " +000000000",
                _ACCOUNT + " " + _TO * 2,
                _ACCOUNT + " +12345",
                " " + _ACCOUNT,
                None,
                {},
            ],
            3: [True, False, 0, -1, 31, 1.0, "3", None],
        }
        for index, values in invalid.items():
            for value in values:
                args = ["sms", _KEY, _ACCOUNT, 10]
                args[index] = value
                with self.subTest(index=index), self.assertRaises(ValueError) as error:
                    fetch_twilio(*args, self.cancelled)
                self.assertNotIn("synthetic", str(error.exception))
                self.assertNotIn(_ACCOUNT, str(error.exception))
        self.get.assert_not_called()

    def test_bounds_text_cleanup_dates_and_omitted_metadata(self):
        result = self.fetch(
            [
                _row(
                    1,
                    body="\x00A\r\nB\rC\u202e!\ud800🤗",
                    date_sent=None,
                    date_created="Tue, 14 May 2024 18:03:00 GMT",
                ),
                _row(2, body="x" * 16010, date_sent="bad"),
                _row(3, body="y" * 16001, date_sent=["invalid"]),
            ]
        )
        rows = result["messages"]
        self.assertEqual(rows[0]["text"], "A\nB\nC!🤗")
        self.assertEqual(rows[0]["date"], "2024-05-14T18:03:00+00:00")
        self.assertEqual(rows[1]["date"], "")
        self.assertEqual(rows[2]["date"], "")
        self.assertEqual([len(m["text"]) for m in rows[1:]], [16000, 16000])
        self.assertEqual(len(result["warnings"]), 1)

    def test_damaged_or_redacted_rows_do_not_leak(self):
        rows = [None, "bad", [], {}, _row(sid="malformed"), _row(sid=[])]
        for key in ("account_sid", "direction", "from", "to", "body", "sid"):
            rows += [_row(**{key: None}), _row(**{key: {}})]
        rows += [_row(body=" \n\t"), _row(body="\x00\u202e")]
        self.assertEqual(self.fetch(rows)["messages"], [])

    def test_unexpected_page_errors_are_static(self):
        for body in (None, [{}], {}, {"messages": "private"}, {"messages": [_row(), _row()]}):
            with self.subTest(body_type=type(body)):
                self.get.return_value = body
                with self.assertRaisesRegex(
                    ValueError, "^Twilio returned an unexpected message list\\.$"
                ):
                    fetch_twilio("sms", _KEY, _ACCOUNT, 1, self.cancelled)

    def test_cancellation_before_and_after_receiving_a_page(self):
        self.cancelled.return_value = True
        with self.assertRaisesRegex(ValueError, "Stopped"):
            self.fetch([_row()])
        self.get.assert_not_called()
        self.cancelled.side_effect = [False, True]
        with self.assertRaisesRegex(ValueError, "Stopped"):
            self.fetch([_row()])
        self.get.assert_called_once()

    def test_provider_denial_propagates_without_retry(self):
        self.get.side_effect = ValueError("Access denied.")
        with self.assertRaisesRegex(ValueError, "Access denied"):
            self.fetch([])
        self.get.assert_called_once()


class TwilioTransportTests(unittest.TestCase):
    @patch("aether.inbox_remote._DirectHTTPS")
    def test_shared_transport_accepts_only_the_expected_request_shape(self, transport):
        connection = transport.return_value
        response = connection.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.getheader.side_effect = lambda name, default=None: {
            "Content-Type": "application/json"
        }.get(name, default)
        for service in ("whatsapp", "sms"):
            for channel in (_ACCOUNT, f"{_ACCOUNT} {_TO}"):
                with self.subTest(service=service, filtered=channel != _ACCOUNT):
                    connection.reset_mock()
                    page = {"messages": [_row(sms=service == "sms")]}
                    response.read1.side_effect = [json.dumps(page).encode("ascii"), b""]
                    result = fetch_twilio(service, _KEY, channel, 30, lambda: False)
                    self.assertEqual(len(result["messages"]), 1)
                    self.assertEqual(transport.call_args.args[0], "api.twilio.com")
                    connection.request.assert_called_once()
                    args, kwargs = connection.request.call_args
                    self.assertEqual(args[0], "GET")
                    self.assertNotIn(_KEY, args[1])
                    self.assertTrue(kwargs["headers"]["Authorization"].startswith("Basic "))
                    connection.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
