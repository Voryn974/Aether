"""Read native accessibility labels only from the synthetic parent application."""

import os
import sys


def controls(element, states):
    if element is None:
        return
    state = element.get_state_set()
    if state.contains(states.FOCUSABLE) and state.contains(states.ENABLED):
        yield element.get_name(), state.contains(states.FOCUSED)
    for index in range(element.get_child_count()):
        yield from controls(element.get_child_at_index(index), states)


def main():
    # Do not connect to a user's accessibility bus if run directly.
    home = os.environ.get("AETHER_PRIVATE_TEST_HOME")
    if (
        not home
        or home != os.environ.get("HOME")
        or not os.environ.get("DBUS_SESSION_BUS_ADDRESS")
        or sys.argv[1:2] != [str(os.getppid())]
        or len(sys.argv) < 3
    ):
        raise SystemExit("Run this through python -m tests.linux_accessibility.")
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi

    focused, *names = sys.argv[2:]
    Atspi.init()
    Atspi.set_timeout(2500, 5000)
    desktop = Atspi.get_desktop(0)
    enabled = set()
    for index in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(index)
        if app and app.get_process_id() == os.getppid():
            enabled.update(controls(app, Atspi.StateType))
    if (focused, True) not in enabled:
        raise SystemExit(f"Missing native focus on {focused!r}.")
    missing = set(names) - {name for name, _ in enabled}
    if missing:
        raise SystemExit(f"Missing enabled controls: {sorted(missing)}")


if __name__ == "__main__":
    main()
