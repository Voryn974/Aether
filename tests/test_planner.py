"""Planner data is separate from prompts, model files and remote providers."""

import os
import sqlite3
import stat
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from aether.planner import DEFAULT_GOALS, Planner
from aether.planner_api import handle


def day(offset=0):
    return (date(2024, 2, 26) + timedelta(days=offset)).isoformat()


WATER = {"kind": "water", "day": day(), "ml": 240}
EVENT = {
    "kind": "event",
    "day": day(),
    "time": "09:30",
    "end": "10:45",
    "name": "Review",
    "note": "First line\nSecond line",
    "done": False,
}
FOCUS = {"kind": "focus", "day": day(), "minutes": 25}
HABIT = {"kind": "habit", "name": "Read", "start": day()}
MEAL = {
    "kind": "meal",
    "day": day(),
    "name": "Oat bowl",
    "slot": "breakfast",
    "servings": 1.25,
    "kcal": 340,
    "protein": 8.5,
    "carbs": 55,
    "fat": 10.25,
    "ingredients": "Oats\nOat milk",
    "instructions": "Simmer until creamy.",
    "source": "Family",
}
RECIPE = {**MEAL, "kind": "recipe"}
del RECIPE["day"]
FOOD = {
    "kind": "food",
    "day": day(),
    "name": "Apple",
    "slot": "snack",
    "serving": "1 apple",
    "kcal": 95,
    "protein": 0.5,
    "carbs": 25,
    "fat": 0.3,
    "source": "Manual",
    "note": "",
}
GROCERY = {"kind": "grocery", "day": day(), "name": "2 apples"}
WORKOUT = {
    "kind": "workout",
    "day": day(),
    "name": "Squat",
    "type": "strength",
    "minutes": 20,
    "sets": 3,
    "reps": 8,
    "weight": 42.5,
    "weightUnit": "kg",
    "muscle": "quads",
    "distance": 0,
    "distanceUnit": "mi",
    "note": "First set",
    "done": False,
}
RECOVERY = {
    "kind": "recovery",
    "day": day(),
    "sleep": 465,
    "hr": 61,
    "hrv": 42,
    "energy": 4,
    "stress": 2,
    "note": "",
}
JOURNAL = {"kind": "journal", "day": day(), "name": "Notes", "note": "Private thoughts"}
EMPTY = {
    "entries": [],
    "streaks": {},
    "goals": {"water": 1893, "kcal": 0, "unit": "oz", "protein": 0, "carbs": 0, "fat": 0},
}


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.base / "Aether # café"
        self.path = self.root / "planner.sqlite3"
        self.plan = self.enterContext(closing(Planner(self.root)))

    def read(self):
        return self.plan.read(day(), day(6), day())

    def test_no_disk_state_before_first_successful_change(self):
        self.assertEqual(self.read(), EMPTY)
        self.assertEqual(self.plan.clear(), 0)
        self.assertFalse(self.root.exists())
        with self.assertRaises(ValueError):
            self.plan.save([WATER, {**EVENT, "id": "f" * 32}])
        self.assertFalse(self.path.exists())
        self.assertEqual(list(self.root.glob("*")), [])

    def test_private_disk_persistence_all_types_and_inclusive_range(self):
        items = [
            HABIT,
            RECIPE,
            WATER,
            FOOD,
            MEAL,
            FOCUS,
            EVENT,
            GROCERY,
            WORKOUT,
            JOURNAL,
            RECOVERY,
        ]
        saved = self.plan.save(items)
        self.assertEqual(len(saved), len(items))
        for record, item in zip(saved, items, strict=True):
            self.assertRegex(record["id"], r"^[0-9a-f]{32}$")
            self.assertEqual({k: v for k, v in record.items() if k != "id"}, item)
        self.assertEqual(list(self.root.iterdir()), [self.path])
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        later, outside = self.plan.save([{**EVENT, "day": day(6)}, {**WATER, "day": day(7)}])
        self.plan.close()
        with closing(Planner(self.root)) as reopened:
            self.assertEqual(reopened.read(day(), day(6))["entries"], [*saved, later])
            self.assertEqual(reopened.read(day(7), day(7))["entries"], [*saved[:2], outside])
            self.assertEqual(reopened.read(day(-5), day(-1))["entries"], saved[:2])

    def test_search_returns_only_calendar_titles_across_dates(self):
        self.plan.save(
            [
                {**EVENT, "day": day(-1200), "name": "Straße", "note": "PRIVATE"},
                {**WORKOUT, "name": "Hill walk", "note": "Park"},
                MEAL,
                {**FOOD, "name": "Private intake"},
                {"kind": "journal", "day": day(), "name": "Private journal", "note": "Park"},
            ]
        )
        event = {"kind": "event", "day": day(-1200), "name": "Straße", "time": EVENT["time"]}
        self.assertEqual(self.plan.search("strasse"), [event])
        self.assertEqual(
            handle(self.plan, "planner-search", {"query": "private"}), {"matches": [event]}
        )
        self.assertEqual(
            self.plan.search("Park"),
            [
                {"kind": "workout", "name": "Hill walk", "day": day()},
            ],
        )
        self.assertEqual(
            self.plan.search("Oat bowl"),
            [
                {"kind": "meal", "name": "Oat bowl", "day": day()},
            ],
        )
        self.assertFalse(self.plan.search("Family"))
        self.assertFalse(self.plan.search("%"))

    def test_calendar_search_is_bounded_and_literal(self):
        self.plan.save([{**EVENT, "day": day(i)} for i in range(18)])
        results = self.plan.search("review")
        self.assertEqual(len(results), 12)
        self.assertEqual(results[0]["day"], day(17))
        for fields in ({}, {"query": ""}, {"query": "x" * 129}, {"query": "%", "limit": 90}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                handle(self.plan, "planner-search", fields)

    def test_private_memory_sessions_and_close(self):
        with closing(Planner()) as first, closing(Planner()) as second:
            first.save([EVENT])[0]["name"] = "Changed"
            self.assertEqual(first.read(day(), day())["entries"][0]["name"], EVENT["name"])
            self.assertEqual(second.read(day(), day()), EMPTY)
        first.close()
        with self.assertRaises(ValueError):
            first.read(day(), day())

    def test_future_intake_and_completed_workouts_rejected_atomically(self):
        future = (date.today() + timedelta(days=1)).isoformat()
        for row in [FOOD, WATER, dict(WORKOUT, done=True)]:
            with self.assertRaisesRegex(ValueError, "future"):
                self.plan.save([EVENT, dict(row, day=future)])
            self.assertEqual(self.plan.read(day(), day()), EMPTY)
        self.assertFalse(self.plan.save([dict(WORKOUT, day=future, done=False)])[0]["done"])

    def test_370_days_maximum_and_unambiguous_leap_dates(self):
        self.assertEqual(self.plan.read(day(), day(369)), EMPTY)
        self.assertEqual(self.plan.read("2024-02-29", "2024-02-29"), EMPTY)
        for args in (
            (day(), day(370)),
            (day(), day(-1)),
            ("2023-02-29", day()),
            ("20240226", day()),
            ("2024-W09-1", day()),
            (None, day()),
            (day(), day(), ""),
            (day(), day(), False),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.plan.read(*args)

    def test_reject_unexpected_types_keys_and_values_before_write(self):
        cases = [
            (EVENT, {"done": 1}),
            (EVENT, {"name": "   "}),
            (EVENT, {"name": "a" * 181}),
            (EVENT, {"note": "x" * 2001}),
            (EVENT, {"time": "0:10"}),
            (EVENT, {"time": "24:00"}),
            (EVENT, {"time": ""}),
            (EVENT, {"time": "23:45"}),
            (EVENT, {"end": "09:30"}),
            (EVENT, {"day": "2024-06-31"}),
            (EVENT, {"id": None}),
            (EVENT, {"id": "invalid"}),
            (HABIT, {"day": day()}),
            (HABIT, {"start": "bad"}),
            (HABIT, {"name": "a\nb"}),
            (FOCUS, {"minutes": 0}),
            (FOCUS, {"minutes": 1441}),
            (WATER, {"ml": 0}),
            (WATER, {"ml": 10001}),
            (WATER, {"ml": True}),
            (WATER, {"ml": 100.0}),
            (FOOD, {"slot": "other"}),
            (FOOD, {"kcal": 12.5}),
            (FOOD, {"carbs": float("inf")}),
            (FOOD, {"fat": -1}),
            (FOOD, {"protein": True}),
            (FOOD, {"serving": "x" * 121}),
            (MEAL, {"servings": 0.1}),
            (MEAL, {"servings": float("nan")}),
            (MEAL, {"source": "x" * 513}),
            (RECIPE, {"instructions": "x" * 8001}),
            (RECIPE, {"ingredients": "x" * 6001}),
            (RECIPE, {"day": day()}),
            (RECIPE, {"name": "x\x00y"}),
            (RECIPE, {"note": "extra"}),
            (RECIPE, {"instructions": "\udfff"}),
            (GROCERY, {"name": "x" * 6101}),
            (GROCERY, {"day": day(1)}),
            (WATER, {"cloud": True}),
            (WATER, {"kind": []}),
        ]
        for index, (item, overrides) in enumerate(cases):
            with self.subTest(index=index), self.assertRaises(ValueError):
                self.plan.save([{**item, **overrides}])
        for invalid in (None, [], {}, [None], [{"kind": "water"}], [WATER] * 65, ["private"]):
            with self.assertRaises(ValueError):
                self.plan.save(invalid)
        self.assertFalse(self.root.exists())

    def test_workout_planning_logging_and_strict_metrics(self):
        (saved,) = self.plan.save([WORKOUT])
        personal = {**saved, "day": day(1), "weightUnit": "lb", "weight": 88.5, "done": True}
        self.assertEqual(self.plan.save([personal]), [personal])
        for category in ("cardio", "sport", "mobility", "other"):
            self.plan.save([{**WORKOUT, "type": category, "distance": 2.5, "distanceUnit": "km"}])
        for field, invalid in {
            "weight": [True, 10001, float("nan")],
            "weightUnit": ["lbs"],
            "distance": [-1, float("inf")],
            "distanceUnit": ["miles"],
            "sets": [1.5, 1001],
            "reps": [-2, 10001],
            "minutes": [1441, True],
            "done": [1],
            "type": ["unknown"],
            "muscle": ["invalid", None],
        }.items():
            for value in invalid:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    self.plan.save([{**personal, field: value}])
        self.assertEqual(self.plan.read(day(1), day(1))["entries"], [personal])

    def test_recovery_uniqueness_limits_and_notes(self):
        (saved,) = self.plan.save([RECOVERY])
        revised = {**saved, "stress": 0, "note": "No rating"}
        self.assertEqual(self.plan.save([revised]), [revised])
        with self.assertRaisesRegex(ValueError, "check-in"):
            self.plan.save([JOURNAL, RECOVERY])
        for field, value in (
            ("sleep", 1441),
            ("hr", False),
            ("hrv", 2001),
            ("energy", 1.5),
            ("stress", 6),
        ):
            with self.assertRaises(ValueError):
                self.plan.save([{**revised, field: value}])
        self.assertEqual(self.read()["entries"], [revised])
        self.plan.save([{**RECOVERY, "day": day(1)}, JOURNAL, JOURNAL])
        self.assertEqual(len(self.read()["entries"]), 4)

    def test_atomic_update_no_type_change_and_batch_delete(self):
        event, water = self.plan.save([EVENT, WATER])
        edited = {**event, "time": "", "end": "", "done": True, "note": "Family's lunch · café"}
        stale = "a" * 32
        for batch in (
            [edited, {**FOCUS, "id": stale}],
            [edited, edited],
            [{**EVENT, "id": water["id"]}],
            [edited, {**water, "ml": -1}],
        ):
            with self.assertRaises(ValueError):
                self.plan.save(batch)
            self.assertEqual(self.read()["entries"], [event, water])
        self.assertEqual(self.plan.save([edited]), [edited])
        for batch in (
            None,
            [],
            [event["id"], stale],
            [water["id"], water["id"]],
            ["wrong"],
            [stale] * 65,
        ):
            with self.assertRaises(ValueError):
                self.plan.delete(batch)
            self.assertEqual(self.read()["entries"], [edited, water])
        self.assertEqual(self.plan.delete([event["id"], water["id"]]), 2)
        self.assertEqual(self.read(), EMPTY)

    def test_habit_checks_relation_uniqueness_updates_and_cascade(self):
        habit, event = self.plan.save([HABIT, EVENT])
        check = {"kind": "check", "habit": habit["id"], "day": day()}
        for overrides in ({"habit": event["id"]}, {"habit": "a" * 32}, {"day": day(-1)}):
            with self.assertRaises(ValueError):
                self.plan.save([{**check, **overrides}])
        (saved,) = self.plan.save([check])
        future = {**habit, "start": day(1)}
        with self.assertRaises(ValueError):
            self.plan.save([WATER, check])
        with self.assertRaises(ValueError):
            self.plan.save([future])
        self.assertEqual(self.read()["entries"], [habit, event, saved])
        self.plan.save([future, {**saved, "day": day(1)}])
        self.assertEqual(self.plan.delete([habit["id"]]), 2)
        self.assertEqual(self.read()["entries"], [event])

    def test_streak_uses_anchor_not_view_and_extends_beyond_93_days(self):
        first, second = self.plan.save([HABIT, {**HABIT, "name": "Stretch"}])
        checks = [
            {"kind": "check", "habit": first["id"], "day": day(n)} for n in [*range(104), 106, 107]
        ]
        for index in range(0, len(checks), 64):
            self.plan.save(checks[index : index + 64])
        for anchor, count in [
            (-1, 0),
            (2, 3),
            (3, 4),
            (103, 104),
            (104, 104),
            (105, 0),
            (107, 2),
            (108, 2),
        ]:
            result = self.plan.read(day(), day(), day(anchor))
            self.assertEqual(result["streaks"], {first["id"]: count, second["id"]: 0})
        self.assertEqual(self.plan.delete([first["id"]]), 107)

    def test_grocery_checks_exact_trimmed_names_unique_per_week(self):
        self.plan.save([GROCERY, {**GROCERY, "day": day(7)}, {**GROCERY, "name": "2 Apples"}])
        with self.assertRaises(ValueError):
            self.plan.save([{**GROCERY, "name": " 2 apples "}])
        self.plan.save([{**GROCERY, "name": "4.5 " + ("x" * 6000)}])
        self.assertEqual(len(self.read()["entries"]), 3)

    def test_planned_meal_logging_unique_across_dates(self):
        (meal,) = self.plan.save([MEAL])
        log = {**FOOD, "source": "Meal plan", "note": "Planned meal " + meal["id"]}
        (food,) = self.plan.save([log])
        self.plan.delete([meal["id"]])
        later = {**log, "day": day(100)}
        with self.assertRaisesRegex(ValueError, day()):
            self.plan.save([WATER, later])
        self.assertEqual(self.read()["entries"], [food])
        self.plan.save([{**later, "id": food["id"]}])
        with self.assertRaisesRegex(ValueError, day(100)):
            self.plan.save([log])
        self.plan.delete([food["id"]])
        self.plan.save([log])

    def test_goals_independent_and_clear_removes_content(self):
        valid = {"water": 2450, "kcal": 0, "unit": "ml", "protein": 123, "carbs": 231, "fat": 91}
        self.assertEqual(self.plan.goals(valid), valid)
        for change in (
            {"unit": "litre"},
            {"water": True},
            {"water": 0},
            {"kcal": -1},
            {"kcal": None},
            {"protein": 1.5},
            {"fat": True},
            {"carbs": 10001},
            {"extra": 0},
        ):
            with self.assertRaises(ValueError):
                self.plan.goals({**valid, **change})
        self.assertEqual(self.read()["goals"], valid)
        self.assertEqual(DEFAULT_GOALS, EMPTY["goals"])
        self.plan.save([{**EVENT, "name": "One uniquely named event"}, RECIPE, WATER])
        self.assertEqual(self.plan.clear(), 3)
        self.assertEqual(self.read(), EMPTY)
        self.assertNotIn(b"One uniquely named event", self.path.read_bytes())

    def test_serialized_threaded_memory_and_disk_access(self):
        with closing(Planner()) as memory, ThreadPoolExecutor(max_workers=4) as pool:
            for plan in (self.plan, memory):
                jobs = list(pool.map(plan.save, [[{**WATER, "ml": n}] for n in range(1, 25)]))
                actual = plan.read(day(), day())["entries"]
                self.assertCountEqual([saved[0] for saved in jobs], actual)

    def _reject_storage(self):
        for action in (self.read, lambda: self.plan.save([WATER]), self.plan.clear):
            with self.assertRaises(ValueError) as error:
                action()
            self.assertNotIn(str(self.root), str(error.exception))

    def test_foreign_or_incompatible_file_never_replaced(self):
        self.root.mkdir()
        self.path.touch(mode=0o600)
        for data in (b"", b"private non-planner data"):
            self.path.write_bytes(data)
            self._reject_storage()
            self.assertEqual(self.path.read_bytes(), data)
        self.path.unlink()
        self.plan.save([EVENT])
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA user_version=2")
            db.commit()
        before = self.path.read_bytes()
        self._reject_storage()
        self.assertEqual(self.path.read_bytes(), before)

    def test_reject_unexpected_schema_and_damaged_rows(self):
        (event,) = self.plan.save([EVENT])
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE extra(name TEXT)")
            db.commit()
        self._reject_storage()
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("DROP TABLE extra")
            db.execute("UPDATE entries SET body='{}'")
            db.commit()
        with self.assertRaises(ValueError):
            self.read()
        with self.assertRaises(ValueError):
            self.plan.save([event])

    def test_root_database_and_sidecar_links_rejected(self):
        original = self.base / "original"
        with closing(Planner(original)) as other:
            other.save([EVENT])
            try:
                self.root.symlink_to(original, target_is_directory=True)
            except OSError:
                self.skipTest("Symbolic links unavailable")
            self._reject_storage()
            self.root.unlink()
            self.root.mkdir()
            for path in (self.path, self.path.with_name(self.path.name + "-journal")):
                path.symlink_to(original / self.path.name)
                self._reject_storage()
                self.assertTrue(path.is_symlink())
                path.unlink()
            self.assertEqual(other.read(day(), day())["entries"][0]["name"], EVENT["name"])

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_unsafe_permissions_and_special_files_rejected(self):
        self.root.mkdir()
        os.mkfifo(self.path, 0o600)
        self._reject_storage()
        self.path.unlink()
        self.plan.save([FOOD])
        self.path.chmod(0o644)
        self._reject_storage()
        self.path.chmod(0o600)
        self.root.chmod(0o777)
        self._reject_storage()

    def test_failed_initial_publish_leaves_no_private_copy(self):
        with (
            patch.object(
                os, "rename" if os.name == "nt" else "link", side_effect=OSError("private path")
            ),
            self.assertRaises(ValueError) as error,
        ):
            self.plan.save([EVENT])
        self.assertNotIn("private path", str(error.exception))
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(self.read(), EMPTY)


if __name__ == "__main__":
    unittest.main()
