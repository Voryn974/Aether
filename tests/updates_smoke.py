"""The installed changelog can be read with no provider connections."""

from aether import __version__
from aether.edition import FULL
from tests.desktop_case import desktop_case


def run():
    with desktop_case() as ui:
        if FULL:
            ui.click('#rail [data-screen="chat"]')
        ui.click("#guide")
        ui.by_text("What’s new")
        ui.wait('document.querySelector(".release-entry[open] li")')
        content = ui.js('document.querySelector("#dialogbody").textContent')
        assert __version__ in content
        for section in ("Added", "Known issues", "Fixed"):
            assert section in content
        assert "###" not in content and "<!--" not in content
        assert ("Full adds Today" in content) == FULL
        ui.check_size()
        ui.by_text("Getting started")
        ui.by_text("What’s new")
        ui.by_text("Done")
        ui.wait('!document.querySelector("#dialog").open')


if __name__ == "__main__":
    run()
