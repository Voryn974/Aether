"""Private calendar, habit, meal and intake records. All text is inert user data."""

from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
import stat
import tempfile
import threading
from contextlib import closing, contextmanager, nullcontext
from datetime import date
from pathlib import Path

DEFAULT_GOALS = {"water": 1893, "kcal": 0, "unit": "oz", "protein": 0, "carbs": 0, "fat": 0}
_WIDGETS = {"schedule", "water", "nutrition", "habits", "focus", "meals", "training", "recovery"}
_MUSCLES = (
    "",
    "chest",
    "back",
    "shoulders",
    "biceps",
    "triceps",
    "forearms",
    "core",
    "quads",
    "hamstrings",
    "glutes",
    "calves",
    "other",
)
_NUTRITION = {"name", "slot", "kcal", "protein", "carbs", "fat", "source"}
_RECIPE = _NUTRITION | {"servings", "ingredients", "instructions"}
_PANTRY_UNITS = ("each", "mg", "g", "kg", "oz", "lb", "ml", "l", "tsp", "tbsp", "fl oz", "cup")
_FIELDS = {
    "event": {"day", "name", "time", "end", "note", "done"},
    "water": {"day", "ml"},
    "food": _NUTRITION | {"day", "serving", "note"},
    "focus": {"day", "minutes"},
    "journal": {"day", "name", "note"},
    "dashboard": {"widgets"},
    "recovery": {"day", "sleep", "hr", "hrv", "energy", "stress", "note"},
    "workout": {
        "day",
        "name",
        "type",
        "minutes",
        "sets",
        "reps",
        "weight",
        "weightUnit",
        "muscle",
        "distance",
        "distanceUnit",
        "note",
        "done",
    },
    "habit": {"name", "start"},
    "check": {"day", "habit"},
    "meal": _RECIPE | {"day"},
    "recipe": _RECIPE,
    "grocery": {"day", "name"},
    # Undated records use the existing entries and profile snapshot format.
    # A batch can have its own date without disappearing from future lists.
    "pantry": {"name", "amount", "unit", "expires"},
    "mealPrefs": {"avoid", "prefer"},
}
_LENGTHS = {
    "name": 180,
    "serving": 120,
    "source": 512,
    "note": 2000,
    "ingredients": 6000,
    "instructions": 8000,
    "avoid": 420,
    "prefer": 420,
}
_ERROR = "Could not open or update the local planner. Check storage and file permissions."
_UNREADABLE = "Planner data is unreadable or from an unsupported version. Keep a backup."
_MISSING = "This item no longer exists. Refresh the planner and try again."


def _day(value) -> date:
    if type(value) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise ValueError("Use a valid calendar date in YYYY-MM-DD format.")


def _identifier(value):
    if type(value) is not str or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ValueError("Invalid planner item ID.")
    return value


def _number(value, label, low, high, *, integer=True):
    if type(value) not in ((int,) if integer else (float, int)) or not low <= value <= high:
        raise ValueError(f"{label} must be between {low} and {high}.")


def _batch(items):
    if type(items) is not list or not 1 <= len(items) <= 64:
        raise ValueError("Choose between 1 and 64 items.")


def _goals(values) -> dict:
    if type(values) is not dict or values.keys() != DEFAULT_GOALS.keys():
        raise ValueError("Include water, calories, water units and nutrient goals.")
    _number(values["water"], "Water goal in ml", 1, 20000)
    _number(values["kcal"], "Calorie goal", 0, 100000)
    for key in ("protein", "carbs", "fat"):
        _number(values[key], key.title() + " goal", 0, 10000)
    if values["unit"] not in ("oz", "ml"):
        raise ValueError("Choose fl oz or ml.")
    return values.copy()


def _entry(values) -> dict:
    if type(values) is not dict or type(values.get("kind")) is not str:
        raise ValueError("Choose an item type.")
    item = values.copy()
    kind = item["kind"]
    if kind == "workout":
        item.setdefault("muscle", "")
    if kind not in _FIELDS or item.keys() - {"kind", "id"} != _FIELDS[kind]:
        raise ValueError("Unexpected or missing planner fields.")
    if "id" in item:
        _identifier(item["id"])
    if "day" in item:
        day = _day(item["day"])
        if kind == "grocery" and day.weekday() != 0:
            raise ValueError("Choose the Monday of the grocery week.")
    for field in _LENGTHS.keys() & item.keys():
        value = item[field]
        # A scaled grocery label can include a full ingredient line and amount.
        limit = 6100 if kind == "grocery" and field == "name" else _LENGTHS[field]
        if type(value) is not str or len(value) > limit:
            raise ValueError(f"Use up to {limit} characters for {field}.")
        if field in ("note", "ingredients", "instructions"):
            value = value.replace("\r\n", "\n").replace("\r", "\n")
        elif "\n" in value or "\t" in value:
            raise ValueError(f"Enter {field} on a single line.")
        if re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]", value):
            raise ValueError("Remove unsupported characters.")
        if field == "name" and not value.strip():
            raise ValueError("Enter a name.")
        item[field] = value.strip()

    if "done" in item and type(item["done"]) is not bool:
        raise ValueError("Choose a completion status.")
    if kind == "event":
        for value in (item["time"], item["end"]):
            if type(value) is not str or (
                value and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value)
            ):
                raise ValueError("Use 24-hour times in HH:MM format.")
        if item["end"] and (not item["time"] or item["end"] <= item["time"]):
            raise ValueError("Choose a start time before the end time.")
    elif kind == "habit":
        _day(item["start"])
    elif kind == "check":
        _identifier(item["habit"])
    elif kind == "water":
        _number(item["ml"], "Water in ml", 1, 10000)
    elif kind == "pantry":
        _number(item["amount"], "Stock quantity", 0.001, 1000000, integer=False)
        if item["unit"] not in _PANTRY_UNITS:
            raise ValueError("Select a pantry unit.")
        if item["expires"] != "":
            _day(item["expires"])
    elif kind == "mealPrefs":
        for key in ("prefer", "avoid"):
            words = [part.strip() for part in item[key].split(",") if part.strip()]
            if len(words) > 24 or any(len(word) > 60 for word in words):
                raise ValueError("Use up to 24 ingredients of up to 60 characters in each list.")
    elif kind == "focus":
        _number(item["minutes"], "Focus minutes", 1, 1440)
    elif kind == "dashboard":
        widgets = item["widgets"]
        if (
            type(widgets) is not list
            or not 1 <= len(widgets) <= len(_WIDGETS)
            or not all(type(key) is str and key in _WIDGETS for key in widgets)
            or len(set(widgets)) != len(widgets)
        ):
            raise ValueError("Choose one or more Today widgets, each only once.")
        item["widgets"] = widgets.copy()
    elif kind == "recovery":
        _number(item["sleep"], "Sleep minutes", 0, 1440)
        _number(item["hr"], "Resting heart rate", 0, 300)
        _number(item["hrv"], "Heart rate variability", 0, 2000)
        _number(item["energy"], "Energy rating", 0, 5)
        _number(item["stress"], "Stress rating", 0, 5)
    elif kind == "workout":
        if item["muscle"] not in _MUSCLES:
            raise ValueError("Choose a primary muscle group.")
        if item["type"] not in ("strength", "cardio", "mobility", "sport", "other"):
            raise ValueError("Choose a workout type.")
        if item["weightUnit"] not in ("kg", "lb") or item["distanceUnit"] not in ("km", "mi"):
            raise ValueError("Choose valid weight and distance units.")
        _number(item["minutes"], "Workout minutes", 0, 1440)
        _number(item["sets"], "Sets", 0, 1000)
        _number(item["reps"], "Reps", 0, 10000)
        _number(item["weight"], "Weight", 0, 10000, integer=False)
        _number(item["distance"], "Distance", 0, 10000, integer=False)
    elif kind in ("food", "meal", "recipe"):
        if item["slot"] not in ("breakfast", "lunch", "dinner", "snack"):
            raise ValueError("Choose a meal slot.")
        _number(item["kcal"], "Calories", 0, 100000)
        for key in ("protein", "carbs", "fat"):
            _number(item[key], key.title(), 0, 10000, integer=False)
        if kind != "food":
            _number(item["servings"], "Servings", 0.25, 100, integer=False)
    return item


# Relational keys enforce per-day checks, per-week grocery items and one food
# log per planned meal. Food history remains independent when a plan is deleted.
_SCHEMA = (
    "CREATE TABLE entries (id TEXT NOT NULL PRIMARY KEY, kind TEXT NOT NULL, day TEXT, "
    "habit TEXT REFERENCES entries(id) ON DELETE CASCADE, grocery TEXT, logged TEXT UNIQUE, "
    "body TEXT NOT NULL, UNIQUE(habit, day), UNIQUE(grocery, day))",
    "CREATE INDEX by_day ON entries(day)",
    "CREATE UNIQUE INDEX daily_checkin ON entries(day) WHERE kind='recovery'",
    "CREATE TABLE goals (id INTEGER PRIMARY KEY CHECK(id=1), water INTEGER NOT NULL, "
    "kcal INTEGER NOT NULL, unit TEXT NOT NULL, protein INTEGER NOT NULL, "
    "carbs INTEGER NOT NULL, fat INTEGER NOT NULL)",
)
_NEW_GOALS = "INSERT INTO goals VALUES(1, :water, :kcal, :unit, :protein, :carbs, :fat)"
_APP_ID = 0x41455448
_MAX_DATABASE = 256 << 20


def _keys(item):
    grocery = logged = None
    if item["kind"] == "grocery":
        grocery = item["name"]
    elif item["kind"] == "food" and item["source"] == "Meal plan":
        match = re.fullmatch(r"Planned meal ([0-9a-f]{32})", item["note"])
        if match:
            logged = match[1]
    return item["id"], item["kind"], item.get("day"), item.get("habit"), grocery, logged


def _decode(row):
    try:
        item = _entry(json.loads(row[-1]))
        if _keys(item) == row[:-1]:
            return item
    except (KeyError, TypeError, ValueError, RecursionError):
        pass
    raise ValueError(_UNREADABLE)


def _current(db, identifier):
    row = db.execute("SELECT * FROM entries WHERE id=?", (identifier,)).fetchone()
    if not row:
        raise ValueError(_MISSING)
    return _decode(row)


def _read_goals(db):
    row = db.execute(
        "SELECT water, kcal, unit, protein, carbs, fat FROM goals WHERE id=1"
    ).fetchone()
    if not row:
        raise ValueError(_UNREADABLE)
    return _goals(dict(zip(DEFAULT_GOALS, row, strict=True)))


def _write_goals(db, values):
    db.execute(
        "UPDATE goals SET water=:water, kcal=:kcal, unit=:unit, "
        "protein=:protein, carbs=:carbs, fat=:fat WHERE id=1",
        values,
    )


def _streak(db, habit, anchor):
    # Walk the indexed checks backwards. The first missed day ends the streak,
    # except that users still have until tonight to check off today's habit.
    target = anchor.toordinal()
    count = 0
    rows = db.execute(
        "SELECT day FROM entries WHERE habit=? AND day<=? ORDER BY day DESC",
        (habit, anchor.isoformat()),
    )
    for (day,) in rows:
        ordinal = _day(day).toordinal()
        if count == 0 and ordinal == target - 1:
            target -= 1
        if ordinal != target:
            break
        count += 1
        target -= 1
    return count


def _write_entry(db, item, update):
    identifier, kind, day, habit, grocery, logged = _keys(item)
    if update and _current(db, identifier)["kind"] != kind:
        raise ValueError("An existing item cannot change type.")
    if habit and _current(db, habit)["kind"] != "habit":
        raise ValueError("Choose a habit to check off.")
    if (
        kind == "mealPrefs"
        and db.execute(
            "SELECT 1 FROM entries WHERE kind='mealPrefs' AND id<>?", (identifier,)
        ).fetchone()
    ):
        raise ValueError("Meal preferences already exist. Reopen them before editing.")
    if (
        kind == "dashboard"
        and db.execute(
            "SELECT 1 FROM entries WHERE kind='dashboard' AND id<>?", (identifier,)
        ).fetchone()
    ):
        raise ValueError("A Today layout already exists. Reopen Today to edit it.")
    if (
        kind == "recovery"
        and db.execute(
            "SELECT 1 FROM entries WHERE kind='recovery' AND day=? AND id<>?", (day, identifier)
        ).fetchone()
    ):
        raise ValueError("Edit the existing recovery check-in for this day.")
    if logged:
        conflict = db.execute(
            "SELECT day FROM entries WHERE logged=? AND id<>?", (logged, identifier)
        ).fetchone()
        if conflict:
            day_logged = _day(conflict[0]).isoformat()
            raise ValueError(
                f"This meal is already logged on {day_logged}. Edit the food log for that date."
            )
    body = json.dumps(item, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    params = (day, habit, grocery, logged, body, identifier)
    if update:
        db.execute(
            "UPDATE entries SET day=?, habit=?, grocery=?, logged=?, body=? WHERE id=?", params
        )
    else:
        db.execute(
            "INSERT INTO entries(day, habit, grocery, logged, body, id, kind) VALUES(?,?,?,?,?,?,?)",
            (*params, kind),
        )


def _check_starts(db, items):
    # Validate the finished batch, so jointly edited starts and checks can move together.
    habits = {i["habit"] for i in items if i["kind"] == "check"}
    habits.update(i["id"] for i in items if i["kind"] == "habit")
    for habit in habits:
        first = db.execute("SELECT min(day) FROM entries WHERE habit=?", (habit,)).fetchone()[0]
        if first and first < _current(db, habit)["start"]:
            raise ValueError("A check cannot come before the start of a habit.")


def _check_previous(db, identifiers, previous):
    """Reject meal, stock or preference adjustments based on outdated records."""
    if previous is None:
        return
    before = _entry(previous)
    if (
        before["kind"] not in ("mealPrefs", "pantry", "food")
        or "id" not in before
        or identifiers != [before["id"]]
        or _current(db, before["id"]) != before
    ):
        raise ValueError("The saved item changed. Refresh the planner before editing it.")


def _connect(path: Path | None = None, *, fresh=True):
    uri = path.as_uri() + "?mode=rw" if path else ":memory:"
    db = sqlite3.connect(uri, timeout=2, isolation_level=None, uri=True, check_same_thread=False)
    try:
        db.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 128 * 1024)
        if hasattr(sqlite3, "SQLITE_DBCONFIG_DEFENSIVE"):
            db.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        if db.execute("PRAGMA foreign_keys").fetchone() != (1,) or db.execute(
            "PRAGMA trusted_schema"
        ).fetchone() != (0,):
            raise ValueError("Update SQLite to use the local planner.")
        if fresh:
            db.execute(f"PRAGMA application_id={_APP_ID}")
            db.execute("PRAGMA user_version=1")
            for sql in _SCHEMA:
                db.execute(sql)
            db.execute(_NEW_GOALS, DEFAULT_GOALS)
        elif (
            db.execute("PRAGMA application_id").fetchone() != (_APP_ID,)
            or db.execute("PRAGMA user_version").fetchone() != (1,)
            or {row[0] for row in db.execute("SELECT sql FROM sqlite_schema WHERE sql IS NOT NULL")}
            != set(_SCHEMA)
        ):
            raise ValueError(_UNREADABLE)
        size = db.execute("PRAGMA page_size").fetchone()[0]
        db.execute(f"PRAGMA max_page_count={_MAX_DATABASE // size}")
        return db
    except BaseException:
        db.close()
        raise


def _exists(path: Path, *, directory=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    valid_type = stat.S_ISDIR if directory else stat.S_ISREG
    if (
        not valid_type(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or (not directory and (info.st_nlink != 1 or info.st_size > _MAX_DATABASE))
        or (
            os.name == "posix"
            and (info.st_uid != os.geteuid() or info.st_mode & (0o022 if directory else 0o077))
        )
    ):
        raise ValueError(_ERROR)
    return True


@contextmanager
def _disk(root, create):
    if str(root).startswith(("//", "\\\\")):
        raise ValueError(_ERROR)
    if create:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = root / "planner.sqlite3"
    present = _exists(root, directory=True) and _exists(path)
    for suffix in ("-journal", "-wal", "-shm"):
        if _exists(root / (path.name + suffix)) and not present:
            raise ValueError(_UNREADABLE)
    if present:
        with closing(_connect(path, fresh=False)) as db:
            yield db
    elif not create:
        with closing(_connect()) as db:
            yield db
    else:
        # Publish only a successful first edit, in one step, with no overwrite.
        descriptor, name = tempfile.mkstemp(prefix=".planner-", suffix=".tmp", dir=root)
        os.close(descriptor)
        temp = Path(name)
        try:
            with closing(_connect(temp)) as db:
                yield db
            if os.name == "nt":
                os.rename(temp, path)
            else:
                os.link(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def _snapshot(db):
    # Keep the planner portable without saving a SQLite file, journal or SQL
    # statement. Re-validate rows on both sides of the protected boundary.
    return {
        "goals": _read_goals(db),
        "entries": [_decode(row) for row in db.execute("SELECT * FROM entries ORDER BY rowid")],
    }


def _memory_planner(profile):
    data = profile.read("planner.json") if profile is not None else None
    db = _connect()
    if data is None:
        return db
    try:
        if set(data) != {"goals", "entries"} or not isinstance(data["entries"], list):
            raise ValueError(_UNREADABLE)
        with db:
            db.execute("BEGIN")
            _write_goals(db, _goals(data["goals"]))
            items = [_entry(item) for item in data["entries"]]
            # A check can be reassigned to a habit created after the check.
            # Keep relative order within each group while restoring parents first.
            for item in sorted(items, key=lambda entry: entry["kind"] != "habit"):
                if "id" not in item:
                    raise ValueError(_UNREADABLE)
                _write_entry(db, item, update=False)
            _check_starts(db, items)
        return db
    except (ValueError, TypeError, KeyError, sqlite3.Error):
        db.close()
        raise ValueError(_UNREADABLE) from None


class Planner:
    """Serialized local transactions. Use an isolated memory database for a temporary session."""

    def __init__(self, root: Path | None = None):
        from .protected import ProtectedProfile
        from .reminders import Reminders

        self.reminders = Reminders(self, root)
        self._protected = root if isinstance(root, ProtectedProfile) else None
        self._root = Path(root).absolute() if root is not None and not self._protected else None
        self._health_review = None
        self._memory = None
        self._closed = False
        self._lock = threading.Lock()

    @contextmanager
    def _transaction(self, *, write=False, create=False):
        with self._lock:
            if self._closed:
                raise ValueError("The planner is closed.")
            try:
                if self._root is None:
                    if self._memory is None:
                        self._memory = _memory_planner(self._protected)
                    connection = nullcontext(self._memory)
                else:
                    connection = _disk(self._root, create)
                with connection as db, db:
                    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                    yield db
                    if self._protected is not None and write:
                        # A failed save rolls the SQLite transaction back too.
                        self._protected.write("planner.json", _snapshot(db))
            except sqlite3.IntegrityError:
                raise ValueError("This habit or grocery item has already been checked.") from None
            except (OSError, sqlite3.Error, UnicodeError):
                raise ValueError(_ERROR) from None

    def read(self, start: str, end: str, anchor: str | None = None, *, meal_links=False) -> dict:
        if not 0 <= (_day(end) - _day(start)).days < 370:
            raise ValueError("Choose a range of up to 370 days.")
        if type(meal_links) is not bool:
            raise ValueError("Choose whether to include meal links.")
        reference = _day(anchor) if anchor is not None else date.today()
        with self._transaction() as db:
            rows = db.execute(
                "SELECT * FROM entries WHERE day IS NULL OR day BETWEEN ? AND ? ORDER BY day, rowid",
                (start, end),
            )
            entries = [_decode(row) for row in rows]
            streaks = {
                entry["id"]: _streak(db, entry["id"], reference)
                for entry in entries
                if entry["kind"] == "habit"
            }
            result = {"entries": entries, "goals": _read_goals(db), "streaks": streaks}
            if meal_links:
                # A planned meal may be logged far outside the visible week.
                # Keep those links separate from all date-based intake totals.
                linked = db.execute(
                    "SELECT f.* FROM entries m JOIN entries f ON f.logged=m.id "
                    "WHERE m.kind='meal' AND m.day BETWEEN ? AND ? "
                    "AND f.kind='food' AND f.day NOT BETWEEN ? AND ?",
                    (start, end, start, end),
                )
                result["linkedFood"] = [_decode(row) for row in linked]
            return result

    def snapshot(self) -> dict:
        with self._transaction() as db:
            return _snapshot(db)

    def pick(self, ids: list[str]) -> dict:
        """Return the calendar events that still exist, by ID."""
        found = {}
        with self._transaction() as db:
            for start in range(0, len(ids), 400):
                part = ids[start : start + 400]
                rows = db.execute(
                    "SELECT * FROM entries WHERE kind='event' AND id IN "
                    f"({','.join('?' for _ in part)})",
                    part,
                )
                found.update((event["id"], event) for event in map(_decode, rows))
        return found

    def busy(self, days: list[str]) -> list[dict]:
        """Return only active time slots for the exact dates in an event draft."""
        _batch(days)
        dates = sorted({_day(day).isoformat() for day in days})
        placeholders = ",".join("?" for _ in dates)
        with self._transaction() as db:
            rows = db.execute(
                f"SELECT * FROM entries WHERE kind='event' AND day IN ({placeholders}) "
                "ORDER BY day, rowid",
                dates,
            )
            return [
                {key: event[key] for key in ("id", "name", "day", "time", "end")}
                for row in rows
                if (event := _decode(row))["time"] and not event["done"]
            ]

    def search(self, query: str) -> list[dict]:
        """Search the calendar's named items, without exposing journal or health logs."""
        if not isinstance(query, str) or not query.strip() or len(query) > 128:
            raise ValueError("Enter a calendar search term up to 128 characters.")
        term = query.strip().casefold()
        matches = []
        with self._transaction() as db:
            rows = db.execute(
                "SELECT * FROM entries WHERE kind IN ('event', 'meal', 'workout') "
                "ORDER BY day DESC, rowid DESC"
            )
            for row in rows:
                item = _decode(row)
                if not any(
                    term in item.get(key, "").casefold() for key in ("name", "day", "time", "note")
                ):
                    continue
                matches.append(
                    {key: item[key] for key in ("name", "kind", "day", "time") if key in item}
                )
                if len(matches) == 12:
                    break
        return matches

    def save(self, entries: list[dict], *, previous=None) -> list[dict]:
        _batch(entries)
        items = [_entry(item) for item in entries]
        today = date.today().isoformat()
        for item in items:
            if item.get("day", "") > today:
                if item["kind"] in ("food", "water"):
                    raise ValueError(
                        "Log food and water for today or an earlier day. Use Meal plan for future meals."
                    )
                if item["kind"] == "workout" and item["done"]:
                    raise ValueError("Keep future workouts planned until their date.")
        updates = [item["id"] for item in items if "id" in item]
        if len(updates) != len(set(updates)):
            raise ValueError("Choose each item once.")
        with self._transaction(write=True, create=True) as db:
            _check_previous(db, [item.get("id") for item in items], previous)
            for item in items:
                update = "id" in item
                if not update:
                    item["id"] = secrets.token_hex(16)
                _write_entry(db, item, update)
            _check_starts(db, items)
        return items

    def delete(self, ids: list[str], *, previous=None) -> int:
        _batch(ids)
        checked = [_identifier(value) for value in ids]
        if len(set(checked)) != len(checked):
            raise ValueError("Choose each item once.")
        with self._transaction(write=True) as db:
            _check_previous(db, checked, previous)
            for identifier in checked:
                _current(db, identifier)
            before = db.total_changes
            db.executemany("DELETE FROM entries WHERE id=?", ((i,) for i in checked))
            return db.total_changes - before

    def meal_week(self, entries: list[dict], *, undo: bool, preferences: dict | None) -> list[dict]:
        """Fill only empty slots, or undo this exact reviewed batch without touching logs."""
        _batch(entries)
        items = [_entry(entry) for entry in entries]
        if type(undo) is not bool or any(
            item["kind"] != "meal" or ("id" in item) != undo for item in items
        ):
            raise ValueError("Choose a new meal plan or its saved entries to undo.")
        days = [_day(item["day"]) for item in items]
        slots = {(item["day"], item["slot"]) for item in items}
        if (max(days) - min(days)).days >= 7 or len(slots) != len(items):
            raise ValueError("Use one proposal per meal slot across up to seven days.")
        with self._transaction(write=True, create=not undo) as db:
            if undo:
                if any(_current(db, item["id"]) != item for item in items):
                    raise ValueError(
                        "An added meal changed. Review the plan and remove meals individually."
                    )
                db.executemany("DELETE FROM entries WHERE id=?", ((item["id"],) for item in items))
                return []
            prefs = db.execute("SELECT * FROM entries WHERE kind='mealPrefs'").fetchone()
            if (_decode(prefs) if prefs else None) != preferences:
                raise ValueError(
                    "Meal preferences changed. Review them before creating a new plan."
                )
            occupied = db.execute(
                "SELECT * FROM entries WHERE kind='meal' AND day BETWEEN ? AND ?",
                (min(days).isoformat(), max(days).isoformat()),
            )
            for row in occupied:
                meal = _decode(row)
                if (meal["day"], meal["slot"]) in slots:
                    raise ValueError(
                        "A meal slot is already filled. Refresh the planner and review the week again."
                    )
            for item in items:
                item["id"] = secrets.token_hex(16)
                _write_entry(db, item, update=False)
        return items

    def goals(self, values: dict) -> dict:
        result = _goals(values)
        with self._transaction(write=True, create=True) as db:
            _read_goals(db)
            _write_goals(db, result)
        return result

    def preview_health(self, fields: dict) -> dict:
        from .health_transfer import HealthReview

        with self._transaction() as db:
            self._health_review = None
            self._health_review, public = HealthReview.open(db, fields)
            return public

    def import_health(self, fields: dict) -> dict:
        with self._transaction(write=True, create=True) as db:
            review = self._health_review
            if review is None or review.expired():
                self._health_review = None
                raise ValueError("This transfer review has expired. Choose the file again.")
            result = review.apply(db, fields)
            self._health_review = None
            return result

    def discard_health(self, token=None, *, expired_only=False, wait=True):
        if not self._lock.acquire(blocking=wait):
            return
        try:
            review = self._health_review
            if review and (token is None or token == review.token):
                if not expired_only or review.expired():
                    self._health_review = None
        finally:
            self._lock.release()

    def clear(self) -> int:
        with self._transaction(write=True) as db:
            self._health_review = None
            count = db.execute("SELECT count(*) FROM entries").fetchone()[0]
            db.execute("DELETE FROM entries")
            db.execute("DELETE FROM goals")
            db.execute(_NEW_GOALS, DEFAULT_GOALS)
            return count

    def close(self):
        with self._lock:
            self._health_review = None
            self._closed = True
            if self._memory is not None:
                self._memory.close()
                self._memory = None
