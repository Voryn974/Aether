"""Check the manual, offline paper journal with hypothetical prices only."""

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from aether.paper import PaperJournal


def trade(**updates):
    return dict(
        {
            "symbol": "BTC",
            "side": "long",
            "quantity": 2,
            "entry": 100,
            "target": 140,
            "stop": 90,
            "fee": 0.1,
            "source": "Example",
            "synthetic": True,
            "note": "Exercise",
        },
        **updates,
    )


class PaperTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.paper = PaperJournal(self.folder)

    def test_fees_paid_both_ways_and_short_direction(self):
        rows = self.paper.handle("paper-open", trade())["entries"]
        first = rows[0]["id"]
        self.assertIsNone(rows[0]["pnl"])
        self.assertEqual(
            self.paper.handle("paper-close", {"id": first, "exit": 125})["entries"][0]["pnl"], 49.55
        )
        with self.assertRaises(ValueError):
            self.paper.handle("paper-close", {"id": first, "exit": 90})
        second = self.paper.handle(
            "paper-open", trade(side="short", target=50, stop=115, synthetic=False)
        )["entries"][0]
        self.paper.handle("paper-close", {"id": second["id"], "exit": 110})
        latest = PaperJournal(self.folder).handle("paper", {})["entries"]
        self.assertEqual(latest[0]["pnl"], -20.42)
        self.assertEqual([e["synthetic"] for e in latest], [False, True])
        self.assertEqual(
            self.paper.handle("paper-delete", {"id": first, "confirm": True})["entries"],
            [latest[0]],
        )
        for confirm in (0, 1, "true", False):
            with self.assertRaises(ValueError):
                self.paper.handle("paper-clear", {"confirm": confirm})
        self.assertEqual(self.paper.handle("paper-clear", {"confirm": True}), {"entries": []})
        self.assertFalse((self.folder / "paper-journal.json").exists())

    def test_invalid_inputs_leave_the_journal_unchanged(self):
        for bad in (
            trade(side="invalid"),
            trade(side="short"),
            trade(quantity=-1),
            trade(quantity=10**20),
            trade(entry=10000, quantity=1e9, target=0),
            trade(fee=5.01),
            trade(fee=float("nan")),
            trade(note="a" * 1001),
            trade(note="\x01"),
            trade(note=False),
            trade(unknown=1),
            trade(synthetic=0),
            trade(symbol="ETH/USD"),
            trade(entry=0),
            trade(target=100),
            trade(quantity=True),
            trade(stop=101),
            trade(quantity=float("inf")),
        ):
            with self.assertRaises(ValueError):
                self.paper.handle("paper-open", bad)
        self.assertEqual(self.paper.handle("paper", {}), {"entries": []})
        item = self.paper.handle("paper-open", trade(stop=0, target=0, quantity=1e-8, fee=0))[
            "entries"
        ][0]
        for invalid in (None, 0, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                self.paper.handle("paper-close", {"id": item["id"], "exit": invalid})
        with self.assertRaises(ValueError):
            self.paper.handle("paper-delete", {"id": item["id"]})
        self.assertEqual(self.paper.handle("paper", {})["entries"], [item])

    def test_simultaneous_local_changes_remain_distinct(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda i: self.paper.handle("paper-open", trade(note=str(i))), range(12)))
        entries = self.paper.handle("paper", {})["entries"]
        self.assertEqual({e["note"] for e in entries}, {str(i) for i in range(12)})
        self.assertEqual(len({e["id"] for e in entries}), 12)


if __name__ == "__main__":
    unittest.main()
