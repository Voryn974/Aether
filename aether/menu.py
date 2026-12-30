"""The order and visibility of pages in the app's menus. Names only, never page contents."""

from __future__ import annotations

import re

from .settings_store import PrivateSettings

_NAME = re.compile(r"[a-z][a-z0-9-]{0,31}")
_GROUPS = 8
_ITEMS = 64


def _names(values):
    return (
        type(values) is list
        and len(values) <= _ITEMS
        and all(type(name) is str and _NAME.fullmatch(name) for name in values)
        and len(set(values)) == len(values)
    )


class MenuStore(PrivateSettings):
    """An empty document means the standard menus.

    Base and Full can share a workspace, and a later version can add pages. The
    interface ignores names it does not know, so they are kept rather than refused.
    """

    name = "menu.json"
    defaults = {}
    max_bytes = 64 << 10

    def validate(self, values):
        error = ValueError("Choose which menu items to show and their order.")
        if type(values) is not dict or len(values) > _GROUPS or not _names(list(values)):
            raise error
        result = {}
        for group, menu in values.items():
            if type(menu) is not dict or menu.keys() != {"order", "hidden"}:
                raise error
            order, hidden = menu["order"], menu["hidden"]
            if not _names(order) or not _names(hidden) or not set(hidden) <= set(order):
                raise error
            result[group] = {"order": order.copy(), "hidden": hidden.copy()}
        return result
