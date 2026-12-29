# Check Linux accessibility labels and focus

Run `python -m tests.linux_accessibility` from a complete checkout with the development Python environment active. The command starts a separate Xvfb display with TCP disabled, a private D-Bus session and a temporary Aether profile. It leaves the normal desktop and screen reader settings alone.

On Debian and Ubuntu, provide `xvfb`, `xauth`, `dbus-daemon`, `libglib2.0-bin`, `at-spi2-core`, `python3-gi` and `gir1.2-atspi-2.0` along with the usual desktop libraries. The test client uses the system `/usr/bin/python3` to load the operating system’s AT-SPI bindings. The application uses the development interpreter.

The walkthrough uses synthetic local model discovery and replies. No account, model installation or device access is needed. A second process asks the accessibility service for focus and enabled control names as the test runs.

- Save a task as a project note and add a private Activity note.
- Reopen a running Planner from Activity. Check that **Task** keeps focus after completion and **Shift+Tab** from **Generate again** reaches **Read draft**.
- Move a draft out of its project and check that the folder regains focus and the draft stays intact.
- Use **Shift+F6** from **Message Aether** to reach **Conversation**, then **F6** to return to the message box.

The check covers the accessibility information exposed by Qt. It does not measure the spoken result, contrast or usability of a full keyboard-only session. For keyboard behavior, also run `python -m tests.accessibility_smoke`. Check actual speech, navigation and focus indicators on the target computers.
