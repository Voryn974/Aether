"""Manage the desktop's current workspace. A scope change always closes the old one."""

from __future__ import annotations

import threading

from .edition import FULL
from .protected import ProfileFolder

PICKER_ACTIONS = {"profile-unlock", "profile-restore", "profile-create", "profile-standard"}
PROFILE_ACTIONS = PICKER_ACTIONS | {
    "profile-state",
    "profile-options",
    "profile-password",
    "profile-backup",
}
DEFAULT_OPTIONS = {"minutes": 15, "history": False, "days": 30}


def _options(data):
    if data is None:
        return DEFAULT_OPTIONS.copy()
    if (
        not isinstance(data, dict)
        or data.keys() != DEFAULT_OPTIONS.keys()
        or type(data["minutes"]) is not int
        or data["minutes"] not in (1, 5, 15, 30, 60)
        or type(data["history"]) is not bool
        or type(data["days"]) is not int
        or data["days"] not in (1, 7, 30, 90, 365, 0)
    ):
        raise ValueError("Choose the lock interval and how long to keep saved chats.")
    return data.copy()


def _standard_copy(app):
    # Model weights, keyrings and connected services are outside this snapshot.
    result = {
        store.name: store.read()
        for store in (app.appearance, app.instructions, app.groups, app.paper)
    }
    if FULL:
        result["planner.json"] = app.planner.snapshot()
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
                self._open(action, payload, chosen)
            elif self.locked or not self.app.profile_store:
                raise ValueError("Unlock a protected profile first.")
            elif action == "profile-options":
                if payload.get("options") is None:
                    raise ValueError("Choose profile settings first.")
                options = _options(payload["options"])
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
            options = _options(store.read("options.json") if store else None)
            replacement = self._workspace(store)
            replacement.history.configure(options)
            if self._closed:
                raise ValueError("Session ended.")
            self.options = options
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
        self._closing = threading.Thread(
            target=self.app.close, name="aether-profile-close", daemon=True
        )
        self._closing.start()
        return True

    def close(self):
        self._closed = True
        self.locked = True
        self.generation += 1
        with self._change:
            if self._closing:
                self._closing.join()
            self.app.close()
