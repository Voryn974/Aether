"""Local planner layout validation, rollback and minimum calendar data retrieval."""

import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

from aether.planner import Planner
from aether.planner_api import handle
from aether.protected import ProtectedProfile

DAY = "2024-02-29"
LAYOUT = {"kind": "dashboard", "widgets": ["habits", "recovery", "nutrition", "focus"]}
EVENT = {
    "kind": "event",
    "day": DAY,
    "time": "09:00",
    "end": "10:00",
    "done": False,
    "name": "An appointment",
    "note": "Private details",
}


class DailyTests(unittest.TestCase):
    def setUp(self):
        self.plan = self.enterContext(closing(Planner()))

    def test_full_validation_before_any_mutation(self):
        for bad in (
            None,
            "water",
            [],
            ["today"],
            ["training", 2],
            ["meals", "meals"],
            ["schedule", []],
            [{"render": "value"}],
            ["recovery"] * 9,
        ):
            with self.subTest(widgets=bad), self.assertRaises(ValueError):
                self.plan.save([EVENT, {**LAYOUT, "widgets": bad}])
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.plan.save([LAYOUT, LAYOUT])
        self.assertEqual(self.plan.snapshot()["entries"], [])

    def test_layout_is_undated_and_persists_and_resets_with_planner(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "planner"
            with closing(Planner(root)) as planner:
                planner.save([EVENT])
                [layout] = planner.save([LAYOUT])
                self.assertEqual(planner.read("2025-01-01", "2025-01-02")["entries"], [layout])
                with self.assertRaises(ValueError):
                    planner.save([LAYOUT])
                [updated] = planner.save([{**layout, "widgets": ["water"]}])
            with closing(Planner(root)) as planner:
                self.assertEqual(planner.read("2023-01-01", "2023-01-31")["entries"], [updated])
                self.assertEqual(planner.clear(), 2)
                self.assertEqual(planner.snapshot()["entries"], [])

    def test_protected_layout_restores_on_another_planner_and_rolls_back_failed_writes(self):
        profile = Mock(spec=ProtectedProfile)
        profile.read.return_value = None
        with closing(Planner(profile)) as first:
            [saved] = first.save([LAYOUT])
            name, payload = profile.write.call_args.args
            self.assertEqual(name, "planner.json")
        profile.read.return_value = payload
        profile.write.side_effect = OSError()
        with closing(Planner(profile)) as restored:
            self.assertEqual(restored.read(DAY, DAY)["entries"], [saved])
            with self.assertRaises(ValueError):
                restored.save([{**saved, "widgets": ["meals"]}])
            self.assertEqual(restored.read(DAY, DAY)["entries"], [saved])

    def test_calendar_lookups_are_bounded_and_omit_unrelated_context(self):
        other = "2025-02-01"
        saved = self.plan.save(
            [
                EVENT,
                {**EVENT, "done": True},
                {**EVENT, "time": "", "end": ""},
                {**EVENT, "day": other},
                {**EVENT, "day": "2024-02-28"},
                {"kind": "journal", "name": "A thought", "note": "Private", "day": DAY},
                LAYOUT,
            ]
        )
        records = handle(self.plan, "planner-busy", {"days": [other, DAY, DAY]})["events"]
        self.assertEqual([event["id"] for event in records], [saved[0]["id"], saved[3]["id"]])
        self.assertEqual(set(records[0]), {"id", "name", "day", "time", "end"})
        for payload in (
            {"days": []},
            {"days": ["2024-02-30"]},
            {"days": [DAY] * 65},
            {"days": [DAY], "notes": True},
            {"days": DAY},
        ):
            with self.assertRaises(ValueError):
                handle(self.plan, "planner-busy", payload)


if __name__ == "__main__":
    unittest.main()
