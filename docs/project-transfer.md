# Transfer one project

Aether Base and Full can exchange a single project through a password-protected `.aetherproject` file. Choose a local drive and transfer the file yourself. No account, model or network connection is required. Editing either copy leaves the other unchanged.

For a complete protected profile, use [Save backup and Restore](profiles.md) with a `.aether` file instead.

## Choose what travels

1. Open **Projects** directly or choose **Profiles → Go to Projects**. Select a named project and choose **Export project**. General has no export action.
2. Expand a title to read the text. Check individual items. **Select references** includes the brief, notes and file snapshots. Memories and saved chats remain separate choices. The project name always travels inside the encrypted file.
3. Choose **Review selection**. Check the counts, model labels and text for private information. A message can quote an attachment, an instruction, an address or a secret even when the source record stays behind. Use **Back** to adjust the selection.
4. Choose a unique transfer password of 12–256 characters. Enter it twice and choose **Save encrypted file**. Pick a new local filename ending in `.aetherproject`. Aether refuses to replace another file.
5. Move the file to the second computer. Keep the password separate and private. If you lose it, you need a new export. Changing a profile password leaves older transfers unchanged.

| Item | What the transfer contains |
| --- | --- |
| Brief | Plain text when selected |
| Notes and snapshots | The selected titles and their saved text. No source folders, links to local files or original attachments |
| Memories | Only individually selected memories assigned to this project. General memories stay behind |
| Saved chats | The saved questions, completed replies, dates and provider and model labels in each selected conversation |

Project defaults, account connections, stored provider keys, provider permissions, previous approvals, profile settings, unrelated records, failed replies and live drafts are excluded. Local filenames can appear in titles and model labels. Treat the exported text as private.

## Open and review

1. Open **Projects → Open transfer**. Enter the transfer password and choose the file. Opening it starts a review. Nothing is added yet.
2. Choose a distinct project name. If the name matches an existing project, Aether suggests a separate copy. To add records to the matching project, choose it in the destination menu. Changing destinations resets the item choices.
3. Expand items and choose each addition. **Approve memory** makes the text available for future selection in that project. It still takes a separate choice to include it in an Assistant prompt.
4. Review any conflicts. Exact duplicates are skipped. For a different note or snapshot with the same name, **Keep both** creates a separately named copy. A competing brief becomes a note. Aether recognizes unchanged copies from a previous transfer if they kept their suggested names. A different conversation with the same opening title becomes a separate chat. Check the proposed copy names before confirming.
5. Choose **Review selection → Add selected items**. Aether checks storage limits before saving the project and its selected chats together. The active conversation and draft stay in place. New projects have no default model. Opening a transfer never starts a model or sends text to one.

**Standard is session only.** Imported projects in Standard disappear when you clear the session or close Aether. Choose a protected profile before importing if you want the records to persist. You can export a project from Standard before leaving it.

## Which chats are available?

Chat transfer requires a protected profile with **Profiles → Save new Assistant conversations** enabled at each end. Enabling it later cannot recover earlier unsaved turns. Session-only conversations, drafts, attachment contents and unsaved turns in an otherwise saved conversation stay out. Select a conversation to include all of its available saved turns.

The destination keeps the original turn dates. A shorter retention period can omit older turns from the review. Aether shows the number omitted. With saving off, no chats can be selected. Reopen the file after changing this setting. Imported replies retain their model labels for reference and are excluded from automatic model context. A reply that was cut off at a length limit carries a short note at the end of its text. Aether turns the note back into the notice when you import the chat. Older versions open the file and show the note as text.

## If a transfer stops

- A review expires after ten minutes. Closing the review, locking the profile or clearing the session discards pending selections. Start again if the project, relevant saved chats or retention settings changed during review.
- If a project or chat limit is reached, choose fewer items or free space. Existing records stay unchanged when validation or saving fails. See [Projects and memory limits](projects.md) and [Saved chat limits](profiles.md).
- If the file fails to open, check its extension, password, completeness and the dates on the two computers. Work from a regular local file. Cloud-backed folders can still synchronize files independently of Aether.
- Transfers use the authenticated encryption and password settings described in [Profiles](profiles.md), with a new random salt and a distinct file type. A generic header, file size and chosen filename remain visible. Avoid personal details in the filename. Delete unneeded copies yourself.
