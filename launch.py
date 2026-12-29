"""Entry point for frozen desktop builds."""

import sys


def start():
    from aether.__main__ import main

    return main()


if __name__ == "__main__":
    if sys.platform == "darwin" and "--check" in sys.argv and sys.stderr is not None:
        # The native build check has no user present to dismiss error dialogs.
        import faulthandler
        import traceback

        faulthandler.dump_traceback_later(55)
        try:
            raise SystemExit(start())
        except Exception:
            traceback.print_exc()
            raise SystemExit(1) from None
        finally:
            faulthandler.cancel_dump_traceback_later()
    raise SystemExit(start())
