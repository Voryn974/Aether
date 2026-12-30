"""Reopen a saved cloud chat after a lock and review what Cloud context can repeat."""

import json
import secrets
from unittest.mock import patch

from aether import generation
from tests.desktop_case import desktop_case

EARLIER = "JSON.stringify([...document.querySelectorAll('.shared-earlier')].map(x=>x.textContent))"


def main():
    password = secrets.token_urlsafe(24)
    with (
        desktop_case() as ui,
        patch.object(generation, "generate", return_value={"text": "Reply"}) as calls,
    ):
        click, js, wait = ui.click, ui.js, ui.wait
        handler = ui.window.handler
        picker = "document.getElementById('profile-picker')?.open"
        ready = "document.documentElement.dataset.ready==='yes'"

        def assistant():
            if js("!!document.querySelector('#rail')"):
                click("#rail [data-screen=chat]")

        def connect():
            handler.app.dispatch("privacy", {"cloud": True})
            handler.app.dispatch("key", {"provider": "openai", "key": "example"})
            click("#privacy")
            wait("document.querySelector('[data-permission=cloud]')?.ariaChecked === 'true'")
            click("#sidebar [data-screen=chat]")

        def choose():
            click("#topmodel")
            click("dialog input[aria-label=OpenAI]")
            ui.by_text("Use model")

        def review(text):
            ui.write("#prompt", text)
            click("#send")
            wait("document.querySelector('.sharing-review')")

        def approve(count):
            ui.by_text("Send once")
            wait(f"document.querySelectorAll('#messages .prose').length === {count}", 10)
            wait("document.querySelector('#send').title !== 'Stop replies'")

        assistant()
        click("#profiles")
        ui.by_text("Create, restore or switch")
        ui.by_text("Close & switch")
        wait(picker, 15)
        wait("document.querySelector('#profile-label')")
        ui.write("#profile-label", "Field notes")
        ui.write("#profile-repeat", password)
        ui.write("#profile-secret", password)
        click("#profile-submit")
        wait(ready, 20)
        assistant()
        click("#profiles")
        click("#profile-history")
        ui.by_text("Apply settings")
        wait(
            "document.getElementById('chat-list-label').innerText.toLowerCase().includes('saving on')"
        )

        connect()
        choose()
        review("Plan a walk")
        approve(1)
        review("Invite Sam")
        ui.by_text("Edit text")
        ui.write(".shared-text textarea", "Invite a friend")
        ui.by_text("Review edits")
        approve(2)

        def turns():
            chats = handler.app.dispatch("chat-history", {})["chats"]
            return chats[0]["turns"] if chats else []

        # Saving is queued behind the reply. Opening Profiles reads through the same queue.
        click("#profiles")
        wait("document.querySelector('#profile-count')?.textContent.startsWith('1 saved')")
        click("#close")
        assert [t["answers"][0].get("unedited") for t in turns()] == [True, None]
        assert "Invite a friend" not in json.dumps(turns())

        js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'l',ctrlKey:true}))")
        wait(picker, 15)
        ui.write("#profile-secret", password)
        click("#profile-submit")
        wait(ready, 20)
        assistant()
        connect()
        choose()
        click("#sessions .session-open")
        wait("document.querySelectorAll('#messages .prose').length === 2")

        # The opt-in never survives. Without it nothing earlier is offered or sent.
        assert js("document.querySelector('#cloud-context').ariaPressed") == "false"
        review("What next?")
        assert js("!document.querySelector('.shared-history')")
        ui.by_text("Cancel")
        click("#cloud-context")
        click("#send")
        wait("document.querySelector('.sharing-review')")
        # The edited question is unknown now, so neither version nor its reply appears.
        assert json.loads(js(EARLIER)) == ["Plan a walk", "Reply"]
        assert "Sam" not in js("document.querySelector('.sharing-review').textContent")
        assert calls.call_count == 2
        approve(3)
        sent = calls.call_args.args[0]
        assert [row["content"] for row in sent["earlier"]] == ["Plan a walk", "Reply"]
        assert sent["prompt"] == "What next?"


if __name__ == "__main__":
    main()
    print("Saved chats repeat only unedited questions after an opt-in and review.")
