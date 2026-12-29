# Check Linux accessibility labels and focus

Run `python -m tests.linux_accessibility` from a complete checkout with the development Python environment active. The command starts a separate Xvfb display with TCP disabled, a private D-Bus session and a temporary Aether profile. It leaves the normal desktop and screen reader settings alone.

On Debian and Ubuntu, provide `xvfb`, `xauth`, `dbus-daemon`, `libglib2.0-bin`, `at-spi2-core`, `python3-gi` and `gir1.2-atspi-2.0` along with the usual desktop libraries. The test client uses the system `/usr/bin/python3` to load the operating system’s AT-SPI bindings. The application uses the development interpreter.

The walkthrough creates a task, reviews a project note, adds a private Activity note and moves a project draft. A second process asks the accessibility service for the focused element and the names of enabled controls in the test app. The final step checks that the move returns focus to the chat’s folder and keeps the draft intact. The test uses an isolated session. No accounts, models or device access are needed.

The check covers the accessibility information exposed by Qt. It does not measure the spoken result, contrast or usability of a full keyboard-only session. For keyboard behavior, also run `python -m tests.accessibility_smoke`. Check actual speech, navigation and focus indicators on the target computers.
