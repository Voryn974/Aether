"""Full planner proposals are atomic and never double-log or consume stock."""

import secrets
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from aether.planner import DEFAULT_GOALS, Planner
from aether.planner_api import handle
from aether.protected import ProfileFolder
from tests.test_planner import FOOD, GROCERY, MEAL, RECIPE, day

PREFERENCES = {"kind": "mealPrefs", "avoid": "Sesame, milk", "prefer": "Cherries"}
LOT = {"kind": "pantry", "name": "Brown rice", "amount": 2.5, "unit": "kg", "expires": day(6)}


def proposal(plan, entries, *, undo=False, preferences=None, **extra):
    payload = {"confirm": True, "preferences": preferences, "entries": entries, "undo": undo}
    return handle(plan, "planner-meal-week", {**payload, **extra})["entries"]


class WeekTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.plan = self.enterContext(closing(Planner(self.root)))

    def test_upgrade_preserves_schema_goals_and_undated_items(self):
        base = self.plan.save([RECIPE, MEAL, FOOD, GROCERY])
        goals = self.plan.goals({**DEFAULT_GOALS, "protein": 105})
        self.plan.close()

        def schema():
            with closing(sqlite3.connect(self.root / "planner.sqlite3")) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (1,))
                return db.execute("SELECT * FROM sqlite_schema").fetchall()

        before = schema()
        with closing(Planner(self.root)) as updated:
            stock = updated.save([LOT, PREFERENCES])
            self.assertEqual(updated.snapshot(), {"entries": base + stock, "goals": goals})
        self.assertEqual(schema(), before)
        with closing(Planner(self.root)) as reopened:
            self.assertEqual(reopened.read(day(100), day(104))["entries"], [base[0], *stock])
            self.assertFalse(reopened.search("brown rice"))
            self.assertFalse(reopened.search("sesame"))
            self.assertEqual(reopened.clear(), len(base) + len(stock))
            self.assertEqual(reopened.snapshot(), {"entries": [], "goals": DEFAULT_GOALS})

    def test_older_log_link_does_not_change_the_requested_date_range(self):
        [meal] = self.plan.save([{**MEAL, "day": day(60)}])
        [logged, _] = self.plan.save(
            [
                {**FOOD, "source": "Meal plan", "note": "Planned meal " + meal["id"]},
                FOOD,
            ]
        )
        query = {"start": day(58), "end": day(62), "anchor": day(60)}
        self.assertNotIn("linkedFood", handle(self.plan, "planner", query))
        result = handle(self.plan, "planner", {**query, "mealLinks": True})
        self.assertEqual(result["entries"], [meal])
        self.assertEqual(result["linkedFood"], [logged])
        self.assertFalse(self.plan.read(day(), day(60), meal_links=True)["linkedFood"])
        with self.assertRaises(ValueError):
            handle(self.plan, "planner", {**query, "mealLinks": 1})
        self.plan.save([{**logged, "kcal": 123}])
        with self.assertRaisesRegex(ValueError, "changed"):
            self.plan.save([{**logged, "kcal": 124}], previous=logged)

    def test_invalid_batches_leave_no_new_items(self):
        for invalid in [
            {**LOT, "amount": 0},
            {**LOT, "amount": True},
            {**LOT, "amount": float("nan")},
            {**LOT, "unit": "scoop"},
            {**LOT, "expires": "2025-02-29"},
            {**LOT, "expires": None},
            {**LOT, "name": " "},
            {**LOT, "slot": "dinner"},
            {**PREFERENCES, "prefer": ["fruit"]},
            {**PREFERENCES, "avoid": "x" * 61},
            {**PREFERENCES, "prefer": ",".join(["pear"] * 25)},
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.plan.save([RECIPE, invalid])
        with self.assertRaisesRegex(ValueError, "already exist"):
            self.plan.save([PREFERENCES, PREFERENCES])
        self.assertFalse(self.plan.snapshot()["entries"])

    def test_stock_adjustments_and_preferences_recheck_displayed_data(self):
        for item, change in [(LOT, {"amount": 1}), (PREFERENCES, {"avoid": "Eggs"})]:
            [before] = self.plan.save([item])
            [after] = self.plan.save([{**before, **change}], previous=before)
            with self.assertRaisesRegex(ValueError, "changed"):
                self.plan.save([before], previous=before)
            with self.assertRaisesRegex(ValueError, "changed"):
                self.plan.delete([before["id"]], previous=before)
            self.assertEqual(self.plan.delete([after["id"]], previous=after), 1)

    def test_review_can_only_fill_empty_slots_and_undo_unchanged_additions(self):
        old = self.plan.save([MEAL, LOT, RECIPE, GROCERY, PREFERENCES])
        prefs = old[-1]
        batch = [{**MEAL, "day": day(i)} for i in range(1, 7)]
        for args in [
            {"entries": batch, "confirm": False, "preferences": prefs},
            {"entries": batch, "preferences": None},
            {"entries": batch, "preferences": prefs, "undo": 1},
            {"entries": batch, "preferences": prefs, "extra": 1},
            {"entries": [*batch, MEAL], "preferences": prefs},
            {"entries": [*batch, old[0]], "preferences": prefs},
            {"entries": [*batch, FOOD], "preferences": prefs},
            {"entries": [*batch, batch[0]], "preferences": prefs},
            {"entries": [*batch, {**MEAL, "day": day(8)}], "preferences": prefs},
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                proposal(self.plan, **args)
            self.assertEqual(self.plan.snapshot()["entries"], old)
        saved = proposal(self.plan, batch, preferences=prefs)
        self.assertEqual(self.plan.snapshot()["entries"], old + saved)
        [logged] = self.plan.save(
            [{**FOOD, "source": "Meal plan", "note": "Planned meal " + saved[0]["id"]}]
        )
        proposal(self.plan, saved, undo=True)
        self.assertEqual(self.plan.snapshot()["entries"], old + [logged])
        saved = proposal(self.plan, batch, preferences=prefs)
        self.plan.save([{**saved[-1], "servings": 3}])
        current = self.plan.snapshot()
        with self.assertRaisesRegex(ValueError, "changed"):
            proposal(self.plan, saved, undo=True)
        self.assertEqual(self.plan.snapshot(), current)

    def test_all_slots_for_one_week_can_be_reviewed_together(self):
        entries = [
            {**MEAL, "day": day(i), "slot": slot}
            for i in range(7)
            for slot in ("breakfast", "lunch", "dinner", "snack")
        ]
        saved = proposal(self.plan, entries)
        self.assertEqual(len(saved), 28)
        proposal(self.plan, saved, undo=True)
        self.assertFalse(self.plan.snapshot()["entries"])

    def test_protected_profile_restore_and_transaction_rollback(self):
        folder = ProfileFolder(self.root / "secure")
        password = secrets.token_urlsafe(18)
        with (
            closing(folder.create("Meal profile", password)) as profile,
            closing(Planner(profile)) as db,
        ):
            uid = profile.uid
            db.save([RECIPE])
        with closing(folder.unlock(uid, password)) as profile, closing(Planner(profile)) as db:
            [lot, prefs] = db.save([LOT, PREFERENCES])
            batch = proposal(db, [MEAL], preferences=prefs)
            snapshot = db.snapshot()
            with patch("aether.protected._write", side_effect=OSError):
                with self.assertRaises(ValueError):
                    proposal(db, batch, undo=True)
                with self.assertRaises(ValueError):
                    db.save([{**lot, "amount": 1}], previous=lot)
            self.assertEqual(db.snapshot(), snapshot)
        self.assertFalse(list(self.root.rglob("planner.sqlite3")))
        with closing(folder.unlock(uid, password)) as profile, closing(Planner(profile)) as db:
            self.assertEqual(db.snapshot(), snapshot)
            proposal(db, batch, undo=True)
            self.assertEqual(
                [e["kind"] for e in db.snapshot()["entries"]], ["recipe", "pantry", "mealPrefs"]
            )
