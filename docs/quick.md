# Search and floating Assistant

Choose **Search** in the top bar, or press **Ctrl+K** on Windows and Linux or **Command+K** on macOS. On smaller windows, look for the magnifying glass.

## Find something or run a command

Search includes the current profile’s loaded conversations, typed drafts, projects, project references and approved memories. It skips raw chat attachment contents and hidden prompt instructions. The project editor opens for matched records. Use **Profiles** to review saved chat settings.

1. Type a few words. The palette looks for commands, pages and text in this session’s chat drafts, messages and replies. Start with `>` for actions only. For example, type `>hardware` to open the local hardware view.
2. Use **Up** or **Down** to move between results, **Home** or **End** for the first or last result and **Enter** to open. **Tab** reaches the source switches and the layout button.
3. Press **Escape** to close. Closing clears the query, results and any extra sources you selected. Reopen Search to start fresh.

For one Assistant model, search for **Select model**. To compare replies, type `>compare`, choose **Compare models**, pick at least two providers and confirm. Opening the chooser leaves your current selection in place until you confirm. You still choose when to send the message. The same **Compare** button in the Assistant header shows just its icon when space is tight.

<!-- full:start -->
Full also searches calendar events, planned meals and workouts across dates. Search by name or ISO date such as `2031-04-16`. Search can also match event times and notes on events or workouts. Open a result to jump to that day. Calendar search returns up to 12 matches, newest dates first. Journal entries, recovery data and food logs stay outside this search.
<!-- full:end -->

### Include a connected source

Both extra source switches start off every time. Connect the source first, then open Search and choose its name.

| Source | What the palette checks |
| --- | --- |
| Obsidian | The current in-memory index of the folder you connected. Search note text, paths or a `#tag`. Opening a result rechecks the connected folder. |
| Inbox | Loaded sender names, subjects and message bodies from currently connected accounts. Unsent email drafts are excluded. Opening a result goes to that message. |

Searching runs locally. Aether does not send the search text to a model or messaging service, start a new Inbox refresh, or search inside file attachments. Previously scheduled Inbox refreshes can still run on their usual schedule. A result can reveal private text on screen, so close the palette before sharing your display.

## Float the current chat

Press **Ctrl+Shift+Space** or **Command+Shift+Space** while Aether has focus. You can also search for **Float assistant**. The same desktop window becomes a small, resizable chat view, requesting an always-on-top position from the window manager. Your selected models, conversation, draft, attachments and cloud approval rules stay in place.

Use the same shortcut again, choose **Restore workspace**, or open another page from Search. Closing the desktop window normally exits the app. Some desktop window managers restrict always-on-top behavior.

### Optional Windows shortcut

Open **Search → Keyboard & layout → Enable Windows shortcut** and review the confirmation. While Aether is running, **Ctrl+Shift+Space** can now bring the current conversation forward over another app. Other people looking at your display may see it. If another app already owns the shortcut, Windows can reject the request.

Aether asks Windows to register just this key combination. It does not install a keyboard hook or record keystrokes. Choose **Disable Windows shortcut** to release it. Clearing the session or quitting also releases it. On macOS and Linux the shortcut works while Aether has focus.

## Adjust the layout

**Search → Keyboard & layout** includes **Comfortable** and **Compact** spacing. In a wide workspace, drag the right edge of the sidebar, or focus it and use **Left** and **Right**. **Home** and **End** select the narrowest or widest setting. Press **Enter** or double-click the divider to reset its width.

Layout changes in this panel last for the current session. Saved themes and backgrounds are managed separately in **Appearance**.
