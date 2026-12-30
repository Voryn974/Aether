"""Representative records written through Aether's public application operations."""

from __future__ import annotations

import secrets
from importlib.util import find_spec

from aether.edition import FULL

DAY = "2024-04-01"
WINDOW = {"start": DAY, "end": DAY, "anchor": DAY}
OPTIONS = {"minutes": 5, "history": True, "days": 0}
PROJECT = "Δ Survey"


def seed(app):
    original = app.dispatch("appearance", {})["defaults"]
    app.dispatch("appearance-save", {**original, "mode": "semi", "accent": "#ba84f2"})
    app.dispatch(
        "instructions-save",
        {
            "enabled": True,
            "text": "Use full sentences.",
            "cloud": False,
            "creative": False,
        },
    )
    app.dispatch(
        "committee-groups-save",
        {
            "groups": [{"name": "Sample", "members": [secrets.token_hex(32)]}],
        },
    )
    app.dispatch(
        "paper-open",
        {
            "symbol": "BTC",
            "side": "long",
            "entry": 40,
            "quantity": 2,
            "target": 55,
            "stop": 35,
            "fee": 0.5,
            "note": "Synthetic journal entry",
            "source": "Manual",
            "synthetic": True,
        },
    )
    shared = snapshot(app, protected=False)
    assert shared["appearance"]["accent"] == "#ba84f2"
    assert shared["instructions"]["text"] == "Use full sentences."
    assert len(shared["committee-groups"]["groups"]) == 1
    (paper,) = shared["paper"]["entries"]
    assert paper["synthetic"] is True and paper["note"] == "Synthetic journal entry"
    if not FULL:
        return
    app.dispatch(
        "planner-goals",
        {
            "water": 2400,
            "kcal": 2200,
            "protein": 125,
            "carbs": 285,
            "fat": 60,
            "unit": "ml",
        },
    )
    oats = {"name": "Oats", "slot": "breakfast", "kcal": 150, "protein": 5.5, "carbs": 27, "fat": 3}
    rows = app.dispatch(
        "planner-save",
        {
            "entries": [
                {"kind": "water", "day": DAY, "ml": 300},
                {"kind": "habit", "start": DAY, "name": "Practice"},
                {
                    "kind": "recovery",
                    "day": DAY,
                    "sleep": 465,
                    "hr": 62,
                    "hrv": 45,
                    "energy": 4,
                    "stress": 2,
                    "note": "Sample",
                },
                {
                    "kind": "meal",
                    "day": DAY,
                    **oats,
                    "source": "Sample",
                    "servings": 1,
                    "ingredients": "40 g oats",
                    "instructions": "Cook.",
                },
            ]
        },
    )["entries"]
    ids = {row["kind"]: row["id"] for row in rows}
    app.dispatch(
        "planner-save",
        {
            "entries": [
                {"kind": "check", "day": DAY, "habit": ids["habit"]},
                {
                    "kind": "food",
                    "day": DAY,
                    **oats,
                    "source": "Meal plan",
                    "serving": "1",
                    "note": "Planned meal " + ids["meal"],
                },
            ]
        },
    )
    result = app.dispatch("planner", WINDOW)
    assert len(result["entries"]) == 6 and result["goals"]["water"] == 2400
    assert result["streaks"][ids["habit"]] == 1


def snapshot(app, *, protected):
    status = app.dispatch("state", {})
    assert status["full"] == FULL and status["locked"] and status["isolated"]
    assert not any(status.get(key) for key in ("keys", "cloud", "downloads", "markets", "inbox"))
    result = {key: app.dispatch(key, {}) for key in ("instructions", "committee-groups", "paper")}
    # Compare the saved trades. Later releases also reply with a revision of them.
    result["paper"] = {"entries": result["paper"]["entries"]}
    result["appearance"] = app.dispatch("appearance", {})["preferences"]
    if FULL:
        planner = app.dispatch("planner", WINDOW)
        result["planner"] = {
            "entries": sorted(planner["entries"], key=lambda entry: entry["id"]),
            "goals": planner["goals"],
            "streaks": planner["streaks"],
        }
    else:
        assert not hasattr(app, "planner")
    if protected:
        result["projects"] = app.dispatch("projects", {})
        result["chats"] = app.dispatch("chat-history", {})["chats"]
        if hasattr(app, "studio_presets"):
            presets = app.dispatch("image-presets", {})["items"]
            if presets:
                result["presets"] = presets
    return result


def compare(actual, expected):
    """Base must preserve an existing Full planner without displaying it."""
    expected = expected.copy()
    if not FULL:
        expected.pop("planner", None)
    elif "planner" not in expected:
        from aether.planner import DEFAULT_GOALS

        expected["planner"] = {"goals": DEFAULT_GOALS, "entries": [], "streaks": {}}
    fields = set(actual) | set(expected)
    changed = sorted(
        k for k in fields if k not in actual or k not in expected or actual[k] != expected[k]
    )
    assert not changed, f"Record groups changed: {changed}"


def record(app, chat, project, question, **flags):
    answers = [
        {
            "text": "Sample reply",
            **flags,
            "source": {"provider": provider, "model": label, "identity": provider + "-fixture"},
        }
        for provider, label in (("ollama", "Studio 3B"), ("lmstudio", "Survey 1B"))
    ]
    turn = {"id": secrets.token_hex(16), "question": question, "answers": answers}
    app.dispatch("chat-record", {"id": chat, "project": project, "turn": turn, "confirm": True})


def populate(app):
    def project(op, **args):
        revision = app.dispatch("projects", {})["revision"]
        request = {"id": "", "op": op, "confirm": True, "revision": revision, **args}
        return app.dispatch("project-change", request)["id"]

    settings = app.dispatch("appearance", {})
    theme = {**settings["themeDefaults"], "font": "system", "radius": 9}
    app.dispatch("appearance-save", {**settings["preferences"], "theme": theme, "presets": []})
    uid = project(
        "save-project",
        title=PROJECT,
        brief="Observe the shore.",
        model={"provider": "ollama", "model": "sample", "effort": "default"},
    )
    for kind, name in (("note", "Plan"), ("file", "Conditions.md")):
        project("save-source", kind=kind, title=name, project=uid, text="At dawn.")
    project("approve-memory", project=uid, text="Use metres.")
    project("approve-memory", project="", text="General memory.")
    project("save-project", title="Separate", brief="Leave this behind.", model=None)
    record(app, secrets.token_hex(16), "", "General question")
    record(app, secrets.token_hex(16), uid, "Describe the inlet.")
    saved = snapshot(app, protected=True)
    assert len(saved["chats"]) == len(saved["projects"]["projects"]) == 2
    assert saved["appearance"]["theme"] == theme


def advance(app, stage, before):
    """Exercise actual writes after the previous documents have been read."""
    current = next(chat for chat in before["chats"] if chat["project"])
    # Older records have no length limit flag. The candidate adds one beside them.
    flags = {"truncated": True} if stage == "candidate" and find_spec("aether.chat_limits") else {}
    record(app, current["id"], current["project"], "Review at " + stage, **flags)
    if stage == "studio":
        recipe = {
            "name": "Twilight",
            "provider": "diffusion",
            "model": secrets.token_hex(32),
            "comfyDesktop": False,
            "turboVariant": "",
            "raw": None,
            "settings": {"width": 512, "height": 512, "steps": 8, "cfg": 5.5, "seed": 42},
        }
        app.dispatch("image-preset-change", {"confirm": True, "save": recipe, "revision": ""})
        assert app.dispatch("image-presets", {})["items"] == [recipe]
    if stage == "planner" and FULL:
        app.dispatch(
            "planner-save",
            {
                "entries": [
                    {"kind": "pantry", "name": "Oats", "amount": 300, "unit": "g", "expires": ""},
                    {"kind": "mealPrefs", "avoid": "cashew", "prefer": "oats"},
                    {"kind": "dashboard", "widgets": ["schedule", "meals", "recovery"]},
                ]
            },
        )
    after = snapshot(app, protected=True)
    updated = next(chat for chat in after["chats"] if chat["id"] == current["id"])
    assert updated["turns"][:-1] == current["turns"]
    assert updated["turns"][-1]["question"] == "Review at " + stage
    assert all(answer.items() >= flags.items() for answer in updated["turns"][-1]["answers"])
    assert [item for item in after["chats"] if not item["project"]] == [
        item for item in before["chats"] if not item["project"]
    ]
    for name in ("projects", "appearance", "instructions", "committee-groups", "paper"):
        assert after[name] == before[name], name
    if stage != "studio":
        assert after["presets"] == before["presets"]
    if FULL:
        old = before["planner"]["entries"]
        new = after["planner"]["entries"]
        assert all(item in new for item in old)
        assert len(new) == len(old) + (3 if stage == "planner" else 0)
        assert after["planner"]["goals"] == before["planner"]["goals"]
