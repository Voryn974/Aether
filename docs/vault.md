# Obsidian notes in Aether

Both Aether editions can work with a local folder of Markdown notes. You can browse alongside Obsidian. Save and pause edits and sync before approving a change. No Obsidian plugin, account, API key or local web server is required.

## Choose a vault

1. Open **Obsidian** in the Assistant sidebar. **Explore example graph** opens a local illustration with invented notes. It uses no files or AI.
2. Use the native folder picker to select a local vault or one of its subfolders. A subfolder limits which notes Aether can see. Links to the rest of the vault will remain unresolved.
3. Search for a phrase, a filename, a folder or a tag like `#weekend`. Select a note to read the text and explore its links and backlinks.

While the Obsidian view is visible, the app checks about every 15 seconds. Checks pause during a dialog or AI writing request. Use **Refresh** for an immediate check. Each refresh checks the selected tree for changes. Aether reads only new or changed note bodies and rebuilds links from the current set. Saved edits from another app become visible after refresh. Changes still in an unsaved editor are invisible. If the selected folder disappears or is replaced, Aether disconnects. Select it again to continue.

Aether keeps this index in memory. Disconnecting drops the index. Closing the application also ends the connection. Text you copied into a draft, chat or saved file can remain there independently. Use **Privacy & keys → Clear session** to clear in-app session data.

## Explore the graph

Choose **Graph** beside **Notes**. Each dot is an indexed note. Colors indicate top-level folders. Large dots have more connections. Arrows show the direction of the selected or highlighted note’s links. A backlink is an incoming reference that Aether derives from another note.

![Sample vault with graph, note reader and backlinks](screenshots/obsidian-graph.png)

- Click a node to read the note. Click a colored link in the note or choose an entry under **Links** or **Backlinks** to follow it. External destinations stay as plain text.
- Use **Entire vault**, **Direct links** or **Two hops**. The last two follow links in either direction from the current note. **Linked only** hides isolated notes. Large graphs draw a sample of background edges, with up to 8,000 lines. Selecting a node still shows its indexed connections in the current view.
- Search within the view by title, folder or tag. Press Enter to open the first match. In **Notes**, search also covers note contents. Select a tag in the reader to run a tag search.
- Drag a node to reposition it or drag the background to pan. Scroll to zoom. The percentage fits the visible graph. Reset restores the layout. Use the expand control for a larger view. With the graph focused, arrow keys change the highlight, Enter opens the note, plus and minus zoom, and 0 fits the view. Escape cancels linking or closes the expanded graph.
- Graph positions and filters are temporary. None of these actions edits the vault or sends a prompt.

## Add a link

1. Select the source note, choose **Link notes** under the graph and click a destination node. For another route, use **Link note** in the reader and search by title or folder.
2. Review the source, destination, exact `[[folder/title]]` text and backup filename. For cross-folder links, choose the actual vault root so that destinations are relative to the expected folder. Aether can only check for ambiguity inside the chosen tree.
3. Save unsaved work and pause editors and sync clients. **Cancel** writes nothing. **Add link** creates a backup beside the source, rechecks both files, appends one wiki link on a separate line and refreshes the graph. The destination file stays unchanged. A link that already resolves in that direction is skipped.

![Reviewing a proposed link before editing the note](screenshots/review-link.png)

A preview applies once to that exact pair. If the file changes, refresh and start again. Aether refuses uncertain cases including ambiguous destinations, open code blocks, mixed line endings and incomplete indexes. Locks cannot prevent every other application from writing. A crash or failed write can still leave a partial append. Check the source and backup before retrying.

The backup has a name like `.aether-<random>.bak`. It is a full copy of the original bytes, outside the Markdown index. Enable hidden files to find it. On Linux and macOS its permissions are owner-only. On Windows it inherits the folder’s access controls. To undo, compare the backup with the current source and remove the added line in your editor. Restore from the backup only if no newer edits need keeping. Keep or remove old backups yourself. A sync client can copy either file.

## Use selected context

Choose **Ask about this note** or include up to six notes using checkboxes, **Include** or Shift-click. The selected titles are shown above the graph. Remove individual picks or clear the selection. Edit the proposed question and quotations, choose the model and supported effort, and check the [custom instructions](instructions.md) preview. A cloud request requires a separate approval. The initial selection is limited to 65,536 characters, and the final request must fit the chosen model.

Assistant’s crystal button, **Obsidian note** in Committee or Agents, and **Inbox → Context & tone → Obsidian note** let you search the connected vault and review a single excerpt. **Add to draft** copies the title and edited text. It does not run a model. Review the draft again before sending. Excerpts can become outdated when the underlying note changes.

## Links and search

- Wiki links such as `[[Trail map]]`, `[[Routes/Trail map#Options|Map]]` and `![[Packing]]` can lead to another indexed note. Heading and block fragments resolve to the note.
- Relative Markdown links like `[Map](../Routes/Trail%20map.md)` work within the chosen folder. External URLs, attachments and unresolved targets stay inert. Aether never follows a link to discover a file.
- A bare wiki name prefers a note in the same folder. Otherwise it must be unique in the index. If multiple notes share the name, specify the vault-relative folder. Duplicate references produce one backlink.
- Search matches a case-insensitive substring in the relative path or note text. Starting a search with `#` matches a complete tag. Tags support letters, digits, underscores, hyphens and nested names such as `#travel/ideas`. Numeric-only tags are excluded.
- The index recognizes common inline links, hashtags and simple `tags` and `aliases` properties at the beginning of a note. Use a comma-separated list or one dash-prefixed item per line. Complex YAML, plugin queries and advanced Markdown syntax are outside this parser. Fenced code, inline code, Obsidian and HTML comments, and double-dollar math are skipped for ordinary body links. The reader makes up to 256 matching occurrences clickable in a note.

## Save a new note

Review the text before saving. Choose **Save to Obsidian** where available, then use the desktop save dialog to choose a new `.md` file inside your vault. Aether creates the file once, preserving any existing file with the same name. The separate **Add link** flow above is the only operation that changes an existing note. Select a different filename if the name is taken.

Use the default literal-text format for material from a model or email. When using Markdown, review links, images, embedded content and plugin-specific commands before opening the result in another application.

## Privacy and limits

Use a local, trusted, fully downloaded folder. Aether skips Windows files marked offline or flagged for retrieval on access. It never runs Obsidian plugins. Filesystem mounts, sync clients and the file picker can have their own network behavior. Saving into a synced folder may upload the new note through another app. For stronger isolation, keep the vault on a private local drive and use the [isolation guide](isolation.md).

Selecting a folder does not send any note to a model. Review the selected context before using AI. Choosing a cloud provider sends the approved prompt to that provider, which may retain it.

- The index includes up to 2,000 UTF-8 Markdown notes, 512 KiB per note and 32 MiB total. Folder traversal stops at 24 nested levels and 50,000 directory entries. Select a smaller folder if the index is incomplete.
- The graph uses up to 96 distinct references, 64 tags and 16 aliases per note. Front matter must close within the first 128 lines. A search can contain up to 256 characters.
- The app excludes hidden folders and files, Obsidian metadata, linked folders, symlinks, hard-linked files, special files, Windows reparse points and inaccessible or invalid text. It rejects whole home folders and drive roots as vaults. It also rejects UNC paths, mapped Windows network drives and filenames reserved by Windows.
- A new note must be nonempty UTF-8 text up to 512 KiB. On Linux and macOS Aether requests owner-only permissions for it. On Windows the file inherits the chosen folder’s access controls. Protect the vault with your device account and disk encryption.

Run `python -m unittest tests.test_vault` from the source folder to exercise the local index and writers against disposable examples. With the desktop dependencies installed, run `python -m tests.graph_smoke` to check navigation, context selection, previews, cancellation, changed files and restoring the original bytes.
