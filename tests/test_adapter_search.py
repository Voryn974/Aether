"""Public searches only send the reviewed query, and never create download IDs."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from aether import adapter_search, models
from aether.app import Workspace
from tests.test_models import Response

CARD = {
    "id": "publisher/spring",
    "pipeline_tag": "text-to-image",
    "tags": ["lora", "base_model:adapter:black-forest-labs/FLUX.1-dev"],
}


class SearchTests(unittest.TestCase):
    def test_display_is_a_small_filtered_projection(self):
        filtered = [
            {"id": "https://elsewhere.invalid/file"},
            {"pipeline_tag": "text-to-video"},
            {"tags": []},
            {"tags": "lora"},
            {"private": True},
            {"disabled": True},
            {"gated": "auto"},
        ]
        cards = [CARD | value for value in filtered]
        self.assertEqual(adapter_search._display(cards), [])
        cards += [None, CARD, CARD, CARD | {"id": "publisher/art", "tags": ["lora"]}]
        self.assertEqual(
            adapter_search._display(cards),
            [
                {"repo": "publisher/spring", "family": "flux1"},
                {"repo": "publisher/art", "family": "unknown"},
            ],
        )
        many = [CARD | {"id": f"publisher/model-{i}"} for i in range(60)]
        self.assertEqual(len(adapter_search._display(many)), 24)

    def test_no_unvalidated_query_is_sent(self):
        with patch.object(models, "_open") as send:
            for invalid in ("a", "", None, "lora/not-a-query", "bad\ninput", "x" * 81):
                with self.assertRaises(ValueError):
                    adapter_search.search(invalid, lambda: False)
            send.assert_not_called()

    def test_refuse_large_or_malformed_reply(self):
        for data in (b"x" * (adapter_search._LIMIT + 1), b"malformed", b"{}"):
            with (
                patch.object(models, "_open", return_value=Response(data)),
                self.assertRaises((ValueError, RuntimeError)),
            ):
                adapter_search.search("clouds", lambda: False)

    def test_session_gates_lookup_and_does_not_record_query(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = Workspace(root / "models", data_root=root / "profile")
        self.addCleanup(app.close)
        api = app.dispatch
        query = "spring flowers"
        payload = {"query": query, "confirm": True}
        with patch.object(
            models, "_open", return_value=Response(json.dumps([CARD]).encode())
        ) as send:
            with self.assertRaisesRegex(ValueError, "off"):
                api("lora-search", payload)
            api("privacy", {"downloads": True})
            with self.assertRaisesRegex(ValueError, "Confirm"):
                api("lora-search", {"query": query})
            send.assert_not_called()
            ticket = api("lora-search", payload)
            for _ in range(200):
                reply = api("status", ticket)
                if reply["status"] != "running":
                    break
                time.sleep(0.005)
            self.assertEqual(reply["result"]["results"][0]["repo"], CARD["id"])
            self.assertFalse(app.hub._offers)
            self.assertNotIn(query, json.dumps(api("state", {})))
            url = urlsplit(send.call_args.args[0])
            self.assertEqual(
                (url.scheme, url.netloc, url.path), ("https", "huggingface.co", "/api/models")
            )
            self.assertEqual(
                parse_qs(url.query),
                {
                    "search": [query],
                    "sort": ["downloads"],
                    "direction": ["-1"],
                    "limit": ["24"],
                    "filter": ["lora"],
                },
            )
            api("lock", {"confirm": True})
            with self.assertRaisesRegex(ValueError, "off"):
                api("lora-search", payload)
            send.assert_called_once()
