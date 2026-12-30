"""Synthetic companion packets, expiration and atomic Full-edition import."""

from __future__ import annotations

import base64
import json
import secrets
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from nacl.bindings import crypto_aead_chacha20poly1305_ietf_encrypt

from aether.app import Workspace
from aether.health_packet import open_packet
from aether.planner import Planner
from aether.planner_api import handle
from aether.protected import ProtectedProfile

WORKOUT = "date,name,type,minutes,distance,distance_unit"
RECOVERY = "date,sleep_minutes,resting_hr_bpm,hrv_ms,energy,stress"
RUN = "2024-02-29,Run,cardio,22,3.5,km"
READING = "2024-02-29,465,64,,,,"
CHECK = "2024-02-29,465,64,35,,"
DAY = "2024-02-29"


def packet(workouts=(), recovery=(), *, source="ios", raw=None, aad=b"Aether Health 1"):
    document = {"format": "aether.health/1", "source": source}
    newline = "\n" if source == "ios" else "\r\n"
    for kind, header, items in (("workouts", WORKOUT, workouts), ("recovery", RECOVERY, recovery)):
        if items:
            document[kind] = newline.join((header, *items, ""))
    if raw is None:
        raw = json.dumps(document, ensure_ascii=False).encode()
    key, nonce = secrets.token_bytes(32), secrets.token_bytes(12)
    encrypted = nonce + crypto_aead_chacha20poly1305_ietf_encrypt(raw, aad, nonce, key)
    return {
        "key": base64.urlsafe_b64encode(key).decode().rstrip("="),
        "packet": base64.b64encode(encrypted).decode(),
    }


def submit(plan, preview, choices, confirm=True):
    return handle(
        plan,
        "planner-health-import",
        {
            "review": preview["review"],
            "choices": choices,
            "confirm": confirm,
        },
    )


class PacketTests(unittest.TestCase):
    def test_phone_framing_and_units(self):
        for source, distance in (("ios", ","), ("android", "0,km")):
            _, entries = open_packet(
                packet(
                    [RUN, f'2024-02-29,"Café ""A"", morning",strength,22,{distance}'],
                    [CHECK],
                    source=source,
                )
            )
            self.assertEqual(len(entries), 3)
            self.assertEqual(entries[1]["distance"], 0)
            self.assertEqual(entries[1]["name"], 'Café "A", morning')
            self.assertEqual(entries[2]["sleep"], 465)

    def test_open_errors_do_not_expose_input(self):
        value = packet([RUN])
        for invalid in (
            {**value, "key": packet([RUN])["key"]},
            {**value, "key": value["key"] + "="},
            {**value, "key": value["key"][:42] + "!"},
            {**value, "packet": value["packet"][:30]},
            {**value, "packet": "." * 70},
            {**value, "path": "file"},
            packet([RUN], aad=b"test-fixture"),
            packet(raw=b"x" * 65537),
        ):
            with self.assertRaises(ValueError) as error:
                open_packet(invalid)
            for name in ("packet", "key"):
                self.assertNotIn(invalid[name], str(error.exception))

    def test_only_known_bounded_rows_and_exact_json_members(self):
        for p in (
            packet(),
            packet([RUN], source="missing"),
            packet(
                raw=b'{"format":"aether.health/1","source":"ios","source":"android","workouts":"x"}'
            ),
            packet(raw=b"\xff\xfb"),
            packet(raw=b'{"source":"ios","password":"private"}'),
            packet([RUN] * 65),
            packet(recovery=[CHECK] * 65),
            packet(recovery=[READING]),
            packet(recovery=["2024-02-29,,,,,"]),
            packet(recovery=["2024-02-29,1441,0,,,"]),
            packet([RUN.replace("Run", "<tag>")]),
            packet([RUN.replace("Run", "=x")]),
            packet([RUN.replace("Run", 'My "run"')]),
            packet([RUN.replace("3.5", "1e3")]),
            packet([RUN.replace("3.5,km", "4,")]),
            packet([RUN.replace("cardio", "unknown")]),
            packet([RUN.replace(DAY, "2023-02-29")]),
            packet([RUN.replace(DAY, "9999-01-01")]),
            packet([RUN], [CHECK.replace(DAY, "2021-02-10")]),
        ):
            with self.assertRaises(ValueError):
                open_packet(p)


class Transfers(unittest.TestCase):
    def setUp(self):
        self.plan = self.enterContext(closing(Planner()))

    def preview(self, workouts=(), recovery=()):
        return handle(self.plan, "planner-health-preview", packet(workouts, recovery))

    def test_all_128_rows_can_land_in_one_encrypted_snapshot(self):
        profile = Mock(spec=ProtectedProfile)
        profile.read.return_value = None
        first = date(2024, 1, 1)
        days = [(first + timedelta(days=i)).isoformat() for i in range(64)]
        with closing(Planner(profile)) as plan:
            rows = packet(
                [RUN.replace(DAY, d) for d in days], [CHECK.replace(DAY, d) for d in days]
            )
            preview = plan.preview_health(rows)
            profile.write.assert_not_called()
            self.assertNotIn(rows["key"], json.dumps(preview))
            self.assertEqual(len(preview["rows"]), 128)
            with self.assertRaises(ValueError):
                submit(plan, preview, ["add"] * 127 + ["use"])
            self.assertFalse(plan.snapshot()["entries"])
            result = submit(plan, preview, ["add"] * 128)
            self.assertEqual(result["added"], 128)
            profile.write.assert_called_once()
            saved = profile.write.call_args.args[1]
            self.assertEqual(len(saved["entries"]), 128)
            for hidden in (rows["key"], rows["packet"], preview["review"]):
                self.assertNotIn(hidden, json.dumps(saved))
            with self.assertRaises(ValueError):
                submit(plan, preview, ["add"] * 128)
            with self.assertRaises(ValueError):
                plan.save(
                    [{k: v for k, v in row.items() if k != "id"} for row in saved["entries"][:65]]
                )

    def test_failed_encrypted_write_rolls_back_both_types(self):
        profile = Mock(spec=ProtectedProfile)
        profile.read.return_value = None
        with closing(Planner(profile)) as plan:
            review = plan.preview_health(packet([RUN], [CHECK]))
            profile.write.side_effect = OSError()
            with self.assertRaises(ValueError):
                submit(plan, review, ["add", "add"])
            self.assertEqual(plan.snapshot()["entries"], [])

    def test_recovery_fill_and_use_preserve_local_notes_and_missing_values(self):
        [local] = self.plan.save(
            [
                dict(
                    kind="recovery",
                    day=DAY,
                    hr=58,
                    hrv=0,
                    energy=3,
                    stress=0,
                    sleep=410,
                    note="Local only",
                )
            ]
        )
        review = self.preview(recovery=[CHECK])
        self.assertNotIn("Local only", json.dumps(review))
        self.assertEqual(review["rows"][0]["choices"], ["fill", "use"])
        submit(self.plan, review, ["fill"])
        [merged] = self.plan.snapshot()["entries"]
        self.assertEqual(merged, {**local, "hrv": 35})
        review = self.preview(recovery=[CHECK])
        submit(self.plan, review, ["use"])
        [merged] = self.plan.snapshot()["entries"]
        self.assertEqual(merged, {**local, "hrv": 35, "sleep": 465, "hr": 64})
        self.assertEqual(self.preview(recovery=[CHECK])["rows"][0]["state"], "matched")

    def test_plan_update_is_explicit_and_preserves_training_details(self):
        _, [entry] = open_packet(packet([RUN]))
        [local] = self.plan.save(
            [{**entry, "done": False, "note": "Do not transfer", "weight": 30, "sets": 3}]
        )
        review = self.preview([RUN])
        self.assertEqual(review["rows"][0]["choices"], ["add", "update-0"])
        for invalid in ([], ["skip"], ["update-1"], ["add", "new"]):
            with self.assertRaises(ValueError):
                submit(self.plan, review, invalid)
        with self.assertRaises(ValueError):
            submit(self.plan, review, ["update-0"], confirm=False)
        result = submit(self.plan, review, ["update-0"])
        self.assertEqual(result["updated"], 1)
        self.assertEqual(self.plan.snapshot()["entries"], [{**local, "done": True}])
        review = self.preview([RUN.replace("Run", "  RUN   ")])
        self.assertEqual(review["rows"][0]["state"], "matched")

    def test_same_file_twice_adds_one_workout_even_if_its_edited_between(self):
        for edit, state in (
            ({}, "matched"),
            ({"note": "Felt good", "sets": 3}, "matched"),
            ({"name": "Morning loop"}, "conflict"),
            ({"type": "sport"}, "conflict"),
            ({"minutes": 25}, "conflict"),
        ):
            with self.subTest(edit=edit), closing(Planner()) as plan:
                submit(plan, plan.preview_health(packet([RUN])), ["add"])
                [saved] = plan.snapshot()["entries"]
                [saved] = plan.save([{**saved, **edit}])
                [row] = plan.preview_health(packet([RUN]))["rows"]
                self.assertEqual(row["state"], state)
                if state == "conflict":
                    self.assertEqual(row["matches"][0]["name"], saved["name"])
                self.assertEqual(plan.snapshot()["entries"], [saved])

    def test_similar_sessions_stay_new_unless_one_was_probably_renamed(self):
        walk = RUN.replace("Run", "Walk")
        submit(self.plan, self.preview([RUN]), ["add"])
        # The saved run has its own row in this file, so the walk is another session.
        review = self.preview([RUN, walk])
        self.assertEqual([r["state"] for r in review["rows"]], ["matched", "new"])
        for other in (
            RUN.replace("Run,cardio", "Yoga,mobility"),
            walk.replace(",22,", ",23,"),
            walk.replace(DAY, "2024-03-01"),
            "2024-02-29,Walk,cardio,0,,",
        ):
            self.assertEqual(self.preview([other])["rows"][0]["state"], "new", other)
        # A deliberate choice can still add a separate session.
        review = self.preview([walk])
        self.assertEqual(review["rows"][0]["choices"], ["add"])
        submit(self.plan, review, ["add"])
        self.assertEqual(len(self.plan.snapshot()["entries"]), 2)

    def test_renaming_a_workout_during_review_requires_a_fresh_comparison(self):
        submit(self.plan, self.preview([RUN]), ["add"])
        [saved] = self.plan.snapshot()["entries"]
        review = self.preview([RUN.replace("Run", "Walk")])
        self.plan.save([{**saved, "name": "Hike"}])
        with self.assertRaisesRegex(ValueError, "changed"):
            submit(self.plan, review, ["add"])

    def test_two_windows_cannot_both_import_the_same_workout(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "profile"
        with closing(Planner(root)) as first, closing(Planner(root)) as second:
            fields = packet([RUN])
            reviews = [plan.preview_health(fields) for plan in (first, second)]
            submit(first, reviews[0], ["add"])
            with self.assertRaisesRegex(ValueError, "changed"):
                submit(second, reviews[1], ["add"])
            self.assertEqual(second.preview_health(fields)["rows"][0]["state"], "matched")
            self.assertEqual(len(second.snapshot()["entries"]), 1)

    def test_transfer_recovers_after_the_app_stops_before_or_after_saving(self):
        # Stop a real process so that nothing can clean up on its way out.
        script = """
import json, os, sys
from pathlib import Path
from aether import health_transfer, planner
root, stage, fields = json.load(sys.stdin)
plan = planner.Planner(Path(root))
review = plan.preview_health(fields)
if stage == "before":
    write = health_transfer._write_entry
    def stop(db, record, update):
        write(db, record, update)
        os._exit(7)
    health_transfer._write_entry = stop
plan.import_health({"review": review["review"], "choices": ["add"], "confirm": True})
os._exit(7)
"""
        fields = packet([RUN])
        for stage, state in (("before", "new"), ("after", "matched")):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as folder:
                root = Path(folder) / "profile"
                with closing(Planner(root)) as plan:
                    [water] = plan.save([{"kind": "water", "day": DAY, "ml": 250}])
                result = subprocess.run(
                    [sys.executable, "-c", script],
                    input=json.dumps([str(root), stage, fields]),
                    text=True,
                    cwd=Path(__file__).parents[1],
                    timeout=60,
                )
                self.assertEqual(result.returncode, 7)
                with closing(Planner(root)) as plan:
                    review = plan.preview_health(fields)
                    self.assertEqual(review["rows"][0]["state"], state)
                    if state == "new":
                        submit(plan, review, ["add"])
                    entries = plan.snapshot()["entries"]
                    self.assertEqual(entries[0], water)
                    self.assertEqual([e["kind"] for e in entries], ["water", "workout"])

    def test_duplicate_rows_and_incompatible_picks_do_not_write(self):
        later = RUN.replace(",22,", ",23,")
        check = CHECK.replace("465", "440")
        review = self.preview([RUN, RUN, later], [CHECK, check])
        self.assertEqual(
            [r["state"] for r in review["rows"]],
            ["conflict", "repeat", "conflict", "conflict", "conflict"],
        )
        with self.assertRaises(ValueError):
            submit(self.plan, review, ["add", "skip", "skip", "add", "add"])
        self.assertFalse(self.plan.snapshot()["entries"])
        submit(self.plan, review, ["add", "skip", "skip", "skip", "add"])
        self.assertEqual(len(self.plan.snapshot()["entries"]), 2)
        preview = self.preview([later, RUN.replace(",22,", ",24,")])
        with self.assertRaisesRegex(ValueError, "only once"):
            submit(self.plan, preview, ["update-0", "update-0"])

    def test_matching_distance_converts_miles_and_preserves_count(self):
        mile = RUN.replace("3.5,km", "1,mi")
        km = RUN.replace("3.5,km", "1.609344,km")
        review = self.preview([mile])
        submit(self.plan, review, ["add"])
        self.assertEqual(self.preview([km])["rows"][0]["state"], "matched")
        review = self.preview([RUN])
        submit(self.plan, review, ["add"])
        self.assertEqual(len(self.plan.snapshot()["entries"]), 2)

    def test_rechecks_current_rows_and_does_not_trust_mutated_preview(self):
        preview = self.preview([RUN], [CHECK])
        preview["rows"][0]["incoming"]["minutes"] = 990
        preview["rows"][1]["choices"].append("use")
        with self.assertRaises(ValueError):
            submit(self.plan, preview, ["add", "use"])
        _, incoming = open_packet(packet([RUN]))
        self.plan.save(incoming)
        with self.assertRaisesRegex(ValueError, "changed"):
            submit(self.plan, preview, ["add", "add"])
        self.assertEqual(len(self.plan.snapshot()["entries"]), 1)

    def test_only_the_active_review_for_this_session_can_write(self):
        first = self.preview([RUN])
        second = self.preview([RUN])
        handle(self.plan, "planner-health-discard", {"review": first["review"]})
        with self.assertRaises(ValueError):
            submit(self.plan, first, ["add"])
        with closing(Planner()) as other, self.assertRaises(ValueError):
            submit(other, second, ["add"])
        self.plan.discard_health(second["review"])
        with self.assertRaises(ValueError):
            submit(self.plan, second, ["add"])
        third = self.preview([RUN])
        with patch("aether.health_transfer.time.monotonic", return_value=float("inf")):
            with self.assertRaisesRegex(ValueError, "expired"):
                submit(self.plan, third, ["add"])
        self.assertFalse(self.plan.snapshot()["entries"])

    def test_clear_lock_and_erase_invalidate_pending_review_without_saving(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = self.enterContext(closing(Workspace(root / "models", data_root=root / "profile")))
        for action in ("lock", "clear", "planner-clear"):
            pending = app.dispatch("planner-health-preview", packet([RUN]))
            app.dispatch(action, {"confirm": True})
            with self.assertRaises(ValueError):
                submit(app.planner, pending, ["add"])
            self.assertFalse(app.planner.snapshot()["entries"])


if __name__ == "__main__":
    unittest.main()
