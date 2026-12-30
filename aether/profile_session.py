"""Manage the desktop's current workspace. A scope change always closes the old one."""

from __future__ import annotations

import threading
import time

from .edition import FULL
from .protected import DEFAULT_OPTIONS, ProfileFolder, profile_options

OPEN_ACTIONS = {"profile-unlock", "profile-restore", "profile-create", "profile-standard"}
PICKER_ACTIONS = OPEN_ACTIONS | {"profile-check-backup"}
PROFILE_ACTIONS = PICKER_ACTIONS | {
    "profile-state",
    "profile-options",
    "profile-password",
    "profile-backup",
}


# Longest timer the planner offers, in milliseconds.
_LONGEST_FOCUS = 1440 * 60000


def _focus_timer(timer):
    """Accept a duration with either an end time or the time left on a paused timer."""
    if not isinstance(timer, dict) or set(timer) not in ({"minutes", "until"}, {"minutes", "left"}):
        raise ValueError("Invalid focus timer.")
    if any(type(value) is not int for value in timer.values()):
        raise ValueError("Invalid focus timer.")
    length = timer["minutes"] * 60000
    if not 0 < length <= _LONGEST_FOCUS:
        raise ValueError("Choose a focus timer from 1 to 1,440 minutes.")
    # A clock correction between the page and this check must not reject a timer.
    if "left" in timer:
        valid = 0 <= timer["left"] <= length
    else:
        valid = 0 < timer["until"] <= time.time() * 1000 + length + 60000
    if not valid:
        raise ValueError("Invalid focus timer.")
    return timer.copy()


def _standard_copy(app):
    # Model weights, keyrings and connected services are outside this snapshot.
    result = {
        store.name: store.read()
        for store in (app.appearance, app.instructions, app.groups, app.paper)
    }
    if FULL:
        result["planner.json"] = app.planner.snapshot()
        reminders = app.planner.reminders.store.read()
        if reminders["items"]:
            result["reminders.json"] = reminders
    return result


class ProfileSession:
    """One host per native window. The locked state only accepts picker commands."""

    def __init__(self, app):
        self.app = app
        self._config = (app.hub.root, app.data_root, app.isolated, app.locked)
        self.folder = ProfileFolder(app.data_root) if app.data_root else None
        self.options = DEFAULT_OPTIONS.copy()
        self._change = threading.Lock()
        self._closed = False
        self._closing = None
        self.generation = 0
        self._focus = {}
        self._focus_lock = threading.Lock()
        # Due times only, for the workspace that was just locked. See lock().
        self.alarms = ()
        self.locked = bool(self._choices())

    def _choices(self):
        if not self.folder:
            return []
        try:
            return self.folder.choices()
        except (ValueError, OSError):
            # Never treat a temporarily unreadable protected folder as a
            # first run and silently show another workspace.
            return [{"id": "", "label": "Profile folder unavailable", "available": False}]

    def status(self):
        return {
            "enabled": self.folder is not None,
            "locked": self.locked,
            "choices": self._choices() if self.locked else [],
            "label": "" if self.locked else self.app.profile_label,
            "protected": not self.locked and self.app.profile_store is not None,
            "options": self.options.copy() if not self.locked else {},
        }

    def submit(self, action, payload, chosen=None):
        if not isinstance(payload, dict) or action not in PROFILE_ACTIONS or self._closed:
            raise ValueError("Invalid profile action.")
        if action == "profile-state":
            return self.status()
        if self.folder is None:
            raise ValueError("No profile folder in a temporary workspace.")
        if payload.get("confirm") is not True:
            raise ValueError("Review this profile action first.")
        if not self._change.acquire(blocking=False):
            raise ValueError("Wait for the previous profile action to finish.")
        try:
            if action in PICKER_ACTIONS:
                if not self.locked:
                    raise ValueError("Lock the current workspace first.")
                if action == "profile-check-backup":
                    if chosen is None or set(payload) != {"confirm", "password"}:
                        raise ValueError("Choose a backup with the native file picker.")
                    self.folder.check_backup(chosen, payload["password"])
                    return {"verified": True}
                self._open(action, payload, chosen)
            elif self.locked or not self.app.profile_store:
                raise ValueError("Unlock a protected profile first.")
            elif action == "profile-options":
                if payload.get("options") is None:
                    raise ValueError("Choose profile settings first.")
                options = profile_options(payload["options"])
                self.app.history.configure(options, persist=True)
                self.options = options
            elif action == "profile-backup" and chosen is not None:
                self.app.history.prune()
                self.app.profile_store.backup(chosen)
            elif action == "profile-password":
                self.app.profile_store.change_password(payload.get("old"), payload.get("password"))
            else:
                raise ValueError("Use the native profile file picker.")
            return self.status()
        except OSError:
            raise ValueError(
                "Could not access the local profile. Check the folder and try again."
            ) from None
        finally:
            self._change.release()

    def focus(self, app, payload):
        """Remember a running focus timer while its workspace is locked.

        Locking still closes the workspace and reloads the page. Only the timer's
        numbers stay here, in memory, for the same profile to collect once it is
        unlocked. They never reach the lock screen, another profile or the disk.
        """
        if app.closed or app is not self.app or self.locked:
            raise ValueError("The workspace is locked.")
        owner = app.profile_store.uid if app.profile_store else ""
        with self._focus_lock:
            if payload == {}:
                return {"timer": self._focus.get(owner)}
            if isinstance(payload, dict) and set(payload) == {"log"}:
                log = payload["log"]
                if not isinstance(log, dict) or set(log) != {"day", "minutes"}:
                    raise ValueError("Invalid focus timer.")
                # Save and forget together. A lock in between must not leave a
                # finished timer behind to be recorded again after unlocking.
                app.dispatch("planner-save", {"entries": [{**log, "kind": "focus"}]})
                self._focus.pop(owner, None)
                return {}
            if not isinstance(payload, dict) or set(payload) != {"timer"}:
                raise ValueError("Invalid focus timer.")
            if payload["timer"] is None:
                self._focus.pop(owner, None)
            else:
                self._focus[owner] = _focus_timer(payload["timer"])
            return {}

    def _workspace(self, store):
        from .app import Workspace

        root, base, isolated, offline = self._config
        offline = offline or self.app.locked
        return Workspace(
            root, data_root=base, isolated=isolated, offline=offline, profile_store=store
        )

    def _open(self, action, payload, chosen):
        if self._closing:
            self._closing.join()
            self._closing = None
        self.app.close()
        label, password = payload.get("label"), payload.get("password")
        store = None
        if action == "profile-unlock":
            store = self.folder.unlock(payload.get("id"), password)
        elif action == "profile-create":
            docs = None
            if type(payload.get("copyStandard", False)) is not bool:
                raise ValueError("Choose whether to copy Standard settings.")
            if payload.get("copyStandard") is True:
                temporary = self._workspace(None)
                try:
                    docs = _standard_copy(temporary)
                finally:
                    temporary.close()
            store = self.folder.create(label, password, docs)
        elif action == "profile-restore":
            if chosen is None:
                raise ValueError("Choose a backup with the native file picker.")
            store = self.folder.restore(chosen, label, password)
        elif action != "profile-standard":
            raise ValueError("Choose an existing profile.")
        replacement = None
        try:
            options = profile_options(store.read("options.json") if store else None)
            replacement = self._workspace(store)
            replacement.history.configure(options)
            if self._closed:
                raise ValueError("Session ended.")
            self.options = options
            self.alarms = ()
            self.app = replacement
            self.generation += 1
            self.locked = False
        except BaseException:
            if replacement:
                replacement.close()
            elif store:
                store.close()
            raise

    def lock(self):
        """Invalidate requests immediately. Slow runtime shutdown stays off the UI thread."""
        if self.locked or self._closed:
            return False
        self.locked = True
        self.generation += 1
        self.options = DEFAULT_OPTIONS.copy()
        if FULL:
            # The desktop can still say that a reminder is due. It has no event
            # text to show, and opening any workspace forgets these times.
            self.alarms = self.app.planner.reminders.alarms
        self._closing = threading.Thread(
            target=self.app.close, name="aether-profile-close", daemon=True
        )
        self._closing.start()
        return True

    def close(self):
        self._closed = True
        self._focus.clear()
        self.alarms = ()
        self.locked = True
        self.generation += 1
        with self._change:
            if self._closing:
                self._closing.join()
            self.app.close()
