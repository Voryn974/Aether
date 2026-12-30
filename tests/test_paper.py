"""Check the manual, offline paper journal with hypothetical prices only."""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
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

    def review(self, paper=None):
        """What the Clear dialog sends for the entries it showed."""
        shown = (paper or self.paper).handle("paper", {})
        return {"confirm": True, "revision": shown["revision"]}

    def run_copy(self, code, *args, **kwargs):
        """Run a second copy of the journal in its own process."""
        script = (
            "import os, sys\nfrom aether import settings_store\n"
            "from aether.paper import PaperJournal\nfrom tests.test_paper import trade\n"
            "paper = PaperJournal(sys.argv[1])\n" + textwrap.dedent(code)
        )
        return subprocess.Popen(
            [sys.executable, "-c", script, str(self.folder), *args],
            cwd=Path(__file__).resolve().parent.parent,
            **kwargs,
        )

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
                self.paper.handle("paper-clear", dict(self.review(), confirm=confirm))
        self.assertEqual(self.paper.handle("paper-clear", self.review())["entries"], [])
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
        self.assertEqual(self.paper.handle("paper", {})["entries"], [])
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

    def test_clear_keeps_changes_saved_after_the_review(self):
        other = PaperJournal(self.folder)
        first = self.paper.handle("paper-open", trade(note="first"))["entries"][0]
        reviewed = self.review()
        other.handle("paper-open", trade(note="added in B"))
        reply = self.paper.handle("paper-clear", reviewed)
        self.assertTrue(reply["changed"])
        self.assertEqual([e["note"] for e in reply["entries"]], ["added in B", "first"])
        self.assertEqual(other.handle("paper", {})["entries"], reply["entries"])
        # The old approval stays spent. Closing or deleting an entry also counts as a change.
        self.assertTrue(self.paper.handle("paper-clear", reviewed)["changed"])
        for action, payload in (
            ("paper-close", {"id": first["id"], "exit": 120}),
            ("paper-delete", {"id": first["id"], "confirm": True}),
        ):
            reviewed = self.review()
            other.handle(action, payload)
            self.assertTrue(self.paper.handle("paper-clear", reviewed)["changed"])
        # A fresh review of the current entries clears them.
        reply = self.paper.handle("paper-clear", self.review())
        self.assertEqual(reply["entries"], [])
        self.assertNotIn("changed", reply)
        self.assertEqual(other.handle("paper", {})["entries"], [])

    def test_clear_needs_the_reviewed_revision(self):
        self.paper.handle("paper-open", trade())
        for revision in ({}, {"revision": None}, {"revision": 1}):
            with self.assertRaises(ValueError):
                self.paper.handle("paper-clear", {"confirm": True, **revision})
        self.assertTrue(
            self.paper.handle("paper-clear", {"confirm": True, "revision": ""})["changed"]
        )
        self.assertEqual(len(self.paper.handle("paper", {})["entries"]), 1)

    def test_running_copies_never_lose_an_added_entry(self):
        code = """
            for i in range(25):
                paper.handle("paper-open", trade(note=sys.argv[2] + str(i)))
        """
        copies = [self.run_copy(code, name) for name in "ab"]
        # Clear repeatedly while both copies save. Count what each clear removed.
        removed = []
        while any(copy.poll() is None for copy in copies):
            shown = self.paper.handle("paper", {})
            if len(shown["entries"]) < 3:
                continue
            reply = self.paper.handle(
                "paper-clear", {"confirm": True, "revision": shown["revision"]}
            )
            if not reply.get("changed"):
                removed += shown["entries"]
        self.assertEqual([copy.wait() for copy in copies], [0, 0])
        kept = self.paper.handle("paper", {})["entries"]
        self.assertEqual(
            sorted(e["note"] for e in removed + kept),
            sorted(name + str(i) for name in "ab" for i in range(25)),
        )

    def test_recovers_after_a_copy_stops_midway(self):
        self.paper.handle("paper-open", trade(note="kept"))
        reviewed = self.review()
        # Each copy exits while holding the lock, just before its change reaches the disk.
        for code in (
            """
            settings_store._write = lambda *a: os._exit(9)
            paper.handle("paper-open", trade(note="unsaved"))
            """,
            """
            shown = paper.handle("paper", {})
            os.unlink = lambda *a, **k: os._exit(9)
            paper.handle("paper-clear", {"confirm": True, "revision": shown["revision"]})
            """,
        ):
            self.assertEqual(self.run_copy(code).wait(), 9)
            self.assertTrue((self.folder / "paper-journal.lock").exists())
            entries = self.paper.handle("paper", {})["entries"]
            self.assertEqual([e["note"] for e in entries], ["kept"])
            # The next change takes over the abandoned lock.
            self.paper.handle("paper-open", trade(note="after"))
            self.assertFalse((self.folder / "paper-journal.lock").exists())
            self.assertTrue(self.paper.handle("paper-clear", reviewed)["changed"])
            newest = self.paper.handle("paper", {})["entries"][0]["id"]
            self.paper.handle("paper-delete", {"id": newest, "confirm": True})
        # If the reply to a finished clear is lost, repeating it cannot remove newer entries.
        self.paper.handle("paper-clear", reviewed)
        self.paper.handle("paper-open", trade(note="newer"))
        self.assertTrue(self.paper.handle("paper-clear", reviewed)["changed"])

    @unittest.skipUnless(os.name == "posix", "Uses a POSIX file size limit")
    def test_full_disk_is_not_reported_as_another_window(self):
        self.paper.handle("paper-open", trade(note="kept"))
        reviewed = self.review()
        copy = self.run_copy(
            """
            import json, resource, signal
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            hard = resource.getrlimit(resource.RLIMIT_FSIZE)[1]
            resource.setrlimit(resource.RLIMIT_FSIZE, (0, hard))
            for action, payload in (
                ("paper-open", trade()),
                ("paper-clear", json.loads(sys.argv[2])),
            ):
                try:
                    paper.handle(action, payload)
                except ValueError as error:
                    print(error, flush=True)
            """,
            json.dumps(reviewed),
            stdout=subprocess.PIPE,
            text=True,
        )
        lines = copy.communicate(timeout=30)[0].splitlines()
        self.assertEqual(copy.returncode, 0)
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertIn("Check free disk space", line)
            self.assertNotIn("another Aether window", line)
        self.assertEqual(self.review(), reviewed)
        # With space available again, the same review still clears.
        self.assertEqual(self.paper.handle("paper-clear", reviewed)["entries"], [])

    def test_busy_copy_leaves_the_journal_unchanged(self):
        self.paper.handle("paper-open", trade(note="kept"))
        reviewed = self.review()
        copy = self.run_copy(
            """
            with paper._exclusive():
                print("held", flush=True)
                sys.stdin.read()
            """,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        with copy:
            self.assertEqual(copy.stdout.readline().strip(), b"held")
            for action, payload in (("paper-clear", reviewed), ("paper-open", trade())):
                with self.assertRaisesRegex(ValueError, "busy in another Aether window"):
                    self.paper.handle(action, payload)
            self.assertEqual(self.review(), reviewed)
        self.assertEqual(self.paper.handle("paper-clear", reviewed)["entries"], [])


if __name__ == "__main__":
    unittest.main()
