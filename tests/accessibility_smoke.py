"""Keyboard and accessible-name checks on the real narrow and wide desktop."""

import json
from threading import Event
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from aether import generation
from tests.appearance_smoke import assistant, open_appearance, save
from tests.desktop_case import desktop_case


def key(ui, code, modifier=Qt.NoModifier):
    # Qt posts keys to a separate renderer process. Do not focus the next
    # control until the previous keystroke actually arrived on this page.
    ui.js("""{
        window.testKeyReceived = false;
        window.addEventListener('keydown', function received(event) {
            if (['Shift', 'Control', 'Meta', 'Alt'].includes(event.key)) return;
            window.removeEventListener('keydown', received, true);
            window.testKeyReceived = true;
        }, true);
    }""")
    QTest.keyClick(ui.window.focusProxy(), code, modifier)
    ui.wait("window.testKeyReceived")


def focused(ui, selector):
    ui.wait(f"document.activeElement.matches({json.dumps(selector)})")


def focus(ui, selector):
    node = f"document.querySelector({json.dumps(selector)})"
    ui.wait(f"{node} && !{node}.disabled")
    ui.js(f"{node}.focus()")
    focused(ui, selector)


def enter(ui, selector):
    focus(ui, selector)
    key(ui, Qt.Key_Return)


def size(ui, width, height):
    ui.window.resize(width, height)
    ui.wait(f"innerWidth === {width} && innerHeight === {height}")
    ui.check_size()


def sidebar_and_models(ui):
    enter(ui, "#collapse")
    focused(ui, "#expand")
    key(ui, Qt.Key_Return)
    focused(ui, "#collapse")
    ui.wait("document.querySelector('#sidebar nav [aria-current=page]')?.dataset.screen==='chat'")
    assert ui.js("document.querySelector('#compare').offsetWidth >= 24")
    key(ui, Qt.Key_K, Qt.ControlModifier)
    focused(ui, "#quick-find")
    ui.write("#quick-find", ">compare models")
    ui.wait("document.querySelector('#quick-results strong')?.textContent==='Compare models'")
    key(ui, Qt.Key_Return)
    ui.wait("document.querySelector('#dialog[open] #dialogtitle')?.textContent==='Compare models'")
    assert ui.js("document.querySelector('#dialogactions .primary').disabled")
    key(ui, Qt.Key_Escape)
    ui.wait("!document.querySelector('dialog[open]')")

    enter(ui, "#topmodel")
    enter(ui, "button[aria-label='Scan Ollama']")
    model = "#dialog select[aria-label='Ollama model']"
    focused(ui, model)
    key(ui, Qt.Key_Down)
    focused(ui, model)
    ui.wait("document.querySelector('#dialog select').value==='Second mock'")
    enter(ui, "#dialogactions .primary")
    focused(ui, "#prompt")
    enter(ui, "#compare")
    ui.wait("document.querySelector('#dialogactions .primary').disabled")
    assert ui.js("document.querySelectorAll('#dialog input:checked').length===1")
    key(ui, Qt.Key_Escape)
    focused(ui, "#compare")
    assert ui.js("document.querySelector('#modelname').textContent==='Second mock'")


def panes(ui):
    """Cycle in both directions, skipping the hidden sidebar and empty history."""
    focus(ui, "#prompt")
    key(ui, Qt.Key_F6)
    focused(ui, "#sidebar nav [aria-current=page]")
    key(ui, Qt.Key_F6)
    focused(ui, "#topmodel")
    key(ui, Qt.Key_F6)
    focused(ui, "#prompt")
    key(ui, Qt.Key_F6, Qt.ShiftModifier)
    focused(ui, "#topmodel")

    key(ui, Qt.Key_K, Qt.ControlModifier)
    focused(ui, "#quick-find")
    key(ui, Qt.Key_F6)
    focused(ui, "#quick-find")
    key(ui, Qt.Key_Escape)
    ui.wait("!document.querySelector('dialog[open]')")

    enter(ui, "#collapse")
    focused(ui, "#expand")
    key(ui, Qt.Key_F6)
    focused(ui, "#prompt")
    key(ui, Qt.Key_F1)
    focused(ui, "#tips-panel")
    key(ui, Qt.Key_F6, Qt.ShiftModifier)
    focused(ui, "#prompt")
    ui.wait("document.querySelector('#tips-panel').hidden")
    key(ui, Qt.Key_F6)
    focused(ui, "#expand")
    key(ui, Qt.Key_Return)
    focused(ui, "#collapse")

    enter(ui, "#sidebar [data-screen=projects]")
    focus(ui, "#quick-open")
    key(ui, Qt.Key_F6)
    focused(ui, "main[aria-label=Projects]")
    key(ui, Qt.Key_F6)
    focused(ui, "#sidebar nav [data-screen=projects]")
    if ui.js("!!document.querySelector('#rail')"):
        enter(ui, "#sidebar [data-screen=today]")
        ui.wait("document.querySelector('#today').childElementCount")
        focus(ui, "#quick-open")
        key(ui, Qt.Key_F6)
        focused(ui, "main[aria-label=Today]")
        key(ui, Qt.Key_F6)
        focused(ui, "#rail nav [data-screen=today]")
        enter(ui, "#rail [data-screen=chat]")
    else:
        enter(ui, "#sidebar [data-screen=chat]")
    focused(ui, "#prompt")


def delayed_scan(ui, compare):
    """A late scan must respect the later selection and the focused provider."""
    started, release = Event(), Event()

    def discover(provider, *_args, **_kwargs):
        if provider == "ollama":
            started.set()
            assert release.wait(30)
            return ["First mock", "Second mock"]
        return ["Local A", "Local B"]

    with patch.object(generation, "discover", side_effect=discover):
        enter(ui, "#compare" if compare else "#topmodel")
        try:
            enter(ui, "[data-picker=ollama-scan]")
            ui.wait_event(started)
            enter(ui, "[data-picker=lmstudio-scan]")
            focused(ui, "[data-picker=lmstudio-model]")
            if not compare:
                key(ui, Qt.Key_Down)
            ui.wait("document.querySelector('[data-picker=lmstudio-model]').value==='Local B'")
        finally:
            release.set()
        ui.wait("!document.querySelector('[data-picker=ollama-scan]').disabled")
        focused(ui, "[data-picker=lmstudio-model]")
        assert ui.js("document.querySelector('[data-picker=lmstudio]').checked")
        assert ui.js("document.querySelector('[data-picker=ollama]').checked") is compare
        if compare:
            assert not ui.js("document.querySelector('#dialogactions .primary').disabled")
            key(ui, Qt.Key_Escape)
        else:
            enter(ui, "#dialogactions .primary")
        ui.wait("!document.querySelector('dialog[open]')")
        assert ui.js("document.querySelector('#modelname').textContent==='Local B'")


def projects_and_drafts(ui):
    enter(ui, "#new-project-chat")
    focused(ui, "#dialogbody input")
    ui.write("#dialogbody input", "Color study")
    ui.write("#dialogbody textarea", "Study the garden. " * 100)
    enter(ui, "#dialogactions .primary")
    focused(ui, "#prompt")
    ui.write("#prompt", "An unsent sketch")
    key(ui, Qt.Key_N, Qt.ControlModifier)
    ui.wait("document.querySelector('.session-entry')")
    ui.write("#prompt", "Keep this active draft")
    enter(ui, "#sessions .session-move")
    focused(ui, "#dialogbody select")
    enter(ui, "#dialogactions button:first-child")
    focused(ui, "#dialogbody input")
    ui.write("#dialogbody input", "Spring")
    enter(ui, "#dialogactions .primary")
    ui.wait("document.querySelector('#sessions .chat-project')?.textContent==='Spring'")
    focused(ui, "#sessions .session-move")
    assert ui.js("document.querySelector('#prompt').value==='Keep this active draft'")

    enter(ui, "#sidebar [data-screen=projects]")
    ui.wait(
        "document.querySelector('#sidebar nav [aria-current=page]')?.dataset.screen==='projects'"
    )
    enter(ui, ".project-link:nth-child(3)")
    focused(ui, ".project-link:nth-child(3)[aria-pressed=true]")
    enter(ui, "button[title='Edit project']")
    enter(ui, "#dialogactions .primary")
    focused(ui, ".project-link[aria-pressed=true]")
    ui.by_text("Add note")
    ui.write("#dialogbody input", "Three colors")
    ui.write("#dialogbody textarea", "A long reference. " * 200)
    enter(ui, "#dialogactions .primary")
    focused(ui, ".project-record")
    ui.by_text("New project chat")
    focused(ui, "#prompt")
    enter(ui, "#project-picker")
    ui.wait("document.querySelectorAll('.reference-choice input').length===2")
    # Don't announce an entire note as the checkbox name.
    assert ui.js("""[...document.querySelectorAll('.reference-choice input')].every(
        c=>c.ariaLabel?.includes('characters') && c.ariaLabel.length<120)""")
    key(ui, Qt.Key_Escape)
    focused(ui, "#project-picker")
    enter(ui, "#sessions .delete")
    enter(ui, "#dialogactions .danger")
    focused(ui, "#sessions .session-open")
    ui.check_size()


def note_focus(ui):
    """Keep the edited row reachable when it grows, disappears or is replaced."""
    button = ".act-role[data-role='1'] .act-note"
    ui.wait("document.querySelector('.act-board')")
    # Start at the bottom edge. A new line of text pushes the button down.
    focus(ui, button)
    ui.js("document.activeElement.scrollIntoView({block:'end'})")
    key(ui, Qt.Key_Return)
    focused(ui, "#act-note")
    ui.write("#act-note", "Evening task\nCheck framing\nChoose a print")
    enter(ui, "#act-note-save")
    focused(ui, button)
    ui.wait("""(() => {
        const note = document.activeElement.getBoundingClientRect();
        const board = document.querySelector('.act-board').getBoundingClientRect();
        return note.top >= board.top && note.bottom <= board.bottom;
    })()""")
    # The note is the only reason this row matches. Do not lose keyboard
    # focus when editing it removes the card from the current results.
    focus(ui, "#act-search")
    ui.write("#act-search", "Check framing")
    ui.wait("document.querySelectorAll('.act-role').length === 1")
    enter(ui, button)
    ui.write("#act-note", "Choose a print")
    enter(ui, "#act-note-save")
    ui.wait("!document.querySelector('.act-role')")
    focused(ui, "#act-search")
    ui.write("#act-search", "")
    # Repaint just as a task completing would, without running a model.
    for cancel in (True, False):
        enter(ui, button)
        focused(ui, "#act-note")
        ui.write("#act-note", "Choose a second print")
        ui.js("""{
            const previous = document.querySelector('.act-role .act-note');
            document.querySelector('#act-search').dispatchEvent(new Event('input'));
            window.noteReplaced = !previous.isConnected;
        }""")
        assert ui.js("window.noteReplaced")
        focused(ui, "#act-note")
        if cancel:
            key(ui, Qt.Key_Escape)
        else:
            enter(ui, "#act-note-save")
        focused(ui, button)
        expected = "Choose a print" if cancel else "Choose a second print"
        assert ui.js("document.querySelector('.act-memo').textContent") == expected


def agent_profiles(ui):
    enter(ui, "#sidebar [data-screen=agents]")
    enter(ui, "#ag-activity")
    note_focus(ui)
    for mode in ("canvas", "activity", "map"):
        enter(ui, "#ag-" + mode)
        focused(ui, "#ag-" + mode + "[aria-pressed=true]")
    for mode, selector in (("map", ".ag-orb"), ("canvas", ".ag-card")):
        enter(ui, "#ag-" + mode)
        enter(ui, selector)
        focused(ui, "#ag-choose")
        ui.write("#ag-task", "A short local task")
        ui.wait("document.querySelector('#ag-fit').inert")
        # Reverse traversal previously put five consecutive controls behind the inspector.
        for _ in range(6):
            key(ui, Qt.Key_Backtab, Qt.ShiftModifier)
            assert ui.js("""(()=>{
                const target=document.activeElement;
                if(target===document.body || target.closest('[inert]')) return false;
                if (!target.closest('.ag-stage,.ag-footer')) return true;
                const r=target.getBoundingClientRect();
                return r.x+r.width/2 < document.querySelector('.ag-inspector').getBoundingClientRect().left;
            })()""")
        key(ui, Qt.Key_Escape)
        focused(ui, selector)
    enter(ui, ".ag-card")
    size(ui, 1240, 830)
    ui.wait("!document.querySelector('#ag-fit').inert")
    focus(ui, "#ag-fit")
    size(ui, 720, 580)
    focused(ui, "#ag-choose")
    key(ui, Qt.Key_Escape)
    focused(ui, ".ag-card")
    enter(ui, "#ag-arrange")
    focused(ui, "#ag-arrange")
    ui.js("for(let i=0;i<7;i++) document.querySelector('#ag-plus').click()")
    focus(ui, ".ag-stage")
    for _ in range(5):
        key(ui, Qt.Key_Tab)
        focused(ui, ".ag-card")
        assert ui.js("""(()=>{
            const card=document.activeElement.getBoundingClientRect();
            const x=card.left+card.width/2, y=card.top+card.height/2;
            const area=document.querySelector('.ag-stage').getBoundingClientRect();
            return x>area.left && x<area.right && y>area.top && y<area.bottom;
        })()""")


def reply_focus(ui):
    """Background replies must leave focus and private text on the right page."""
    enter(ui, "#new")
    enter(ui, "#topmodel")
    enter(ui, "[data-picker=ollama-scan]")
    focused(ui, "[data-picker=ollama-model]")
    enter(ui, "#dialogactions .primary")
    focused(ui, "#prompt")
    assert ui.js("!document.getElementById('messages').hasAttribute('aria-live')")
    status = "document.getElementById('reply-status').textContent"

    for area, target in [
        ("chat", "#sessions .current .session-move"),
        ("chat", "#messages button[aria-label='Copy response']"),
        ("projects", "#projects .project-conversation .project-chat"),
        ("agents", "#ag-activity"),
    ]:
        started, release = Event(), Event()

        def delayed(*_args, **_kwargs):
            started.set()
            assert release.wait(30)
            return {"text": "Private reply for a test."}

        with patch.object(generation, "generate", side_effect=delayed):
            ui.write("#prompt", "Private question for a test")
            enter(ui, "#send")
            try:
                ui.wait_event(started)
                ui.wait(status + " === 'Waiting for a reply.'")
                focus(ui, "#prompt")
                key(ui, Qt.Key_F6, Qt.ShiftModifier)
                focused(ui, "#messages[aria-label=Conversation]")
                key(ui, Qt.Key_F6)
                focused(ui, "#prompt")
                if area != "chat":
                    enter(ui, f"#sidebar [data-screen={area}]")
                    ui.wait(status + " === ''")
                focus(ui, target)
                ui.js("window.replyFocus = document.activeElement")
            finally:
                release.set()
            ui.wait("document.getElementById('send').title !== 'Stop replies'", 10)
            assert ui.js("document.activeElement === window.replyFocus")
            ui.js("delete window.replyFocus")
            assert ui.js(status) == ("Reply ready." if area == "chat" else "")
            if area == "projects":
                ui.wait("document.querySelector('.project-chat').textContent.includes('turn')")
            if area != "chat":
                enter(ui, "#sidebar [data-screen=chat]")
                focused(ui, "#prompt")
                assert ui.js(status) == ""
    stop_final_reply(ui, status)
    enter(ui, "#new")
    assert ui.js(status) == ""


def stop_final_reply(ui, status):
    """Stop wins even when the renderer is waiting on a completed job."""
    ready, cancelled, release = Event(), Event(), Event()
    dispatch = ui.app.dispatch

    def delayed(action, payload):
        if action == "cancel":
            cancelled.set()
        result = dispatch(action, payload)
        if action == "status" and result.get("status") == "done":
            ready.set()
            assert release.wait(15)
        return result

    with (
        patch.object(generation, "generate", return_value={"text": "Late text"}),
        patch.object(ui.app, "dispatch", delayed),
    ):
        ui.write("#prompt", "Stop before the result arrives")
        enter(ui, "#send")
        try:
            ui.wait_event(ready)
            enter(ui, "#send")
            ui.wait_event(cancelled)
        finally:
            release.set()
        ui.wait(status + " === 'Reply stopped.'")
        assert ui.js("!document.querySelector('#messages').textContent.includes('Late text')")


def review(ui):
    ui.window.activateWindow()
    ui.window.setFocus()
    assistant(ui)
    open_appearance(ui)
    ui.click("#modes [data-mode=light]")
    ui.click("#wall-plain")
    save(ui)
    size(ui, 720, 580)
    with (
        patch.object(generation, "discover", return_value=["First mock", "Second mock"]),
        patch.object(generation, "generate") as generate,
    ):
        sidebar_and_models(ui)
        panes(ui)
        delayed_scan(ui, compare=False)
        delayed_scan(ui, compare=True)
        projects_and_drafts(ui)
        agent_profiles(ui)
        generate.assert_not_called()
        reply_focus(ui)
    assert not ui.app.dispatch("request-monitor", {})["requests"]


if __name__ == "__main__":
    with desktop_case(isolated=True) as case:
        review(case)
        print("Narrow and wide keyboard checks passed.")
