# Projects and approved memory

Open **Projects** beside Assistant in Base or Full. **General** contains chats without a project and approved memories available to any chat. A dot marks the workspace active in Assistant. Browsing a project only shows its records.

**Check the storage message before starting.** In a session without a protected profile, projects and memories disappear when you clear the session or close Aether. A protected profile can save them locally. Chat retention is a separate choice. Saving a project never turns on chat history.

To take a project to a second computer, see [Transfer one project](project-transfer.md). You choose which records travel in the encrypted file and which ones to add when you open it.

## Start a project

1. Choose **New project**, give it a name and optionally write a brief. A project brief can describe a goal or constraints. Use **Custom instructions** for global response rules.
2. Optionally choose a default chat model and reasoning effort. For downloaded models, run **Start & test** in Model library. For Ollama or LM Studio, first scan the service in Assistant. Set up cloud providers separately in **Privacy & keys**.
3. Choose **Create project**, then **New project chat**. Opening a project chat selects its available default. An unavailable default leaves the model unselected. Opening the chat never starts a runtime, downloads a model or connects a provider.
4. Reopen conversations under **Chats**. For a shortcut, select the folder beside **New chat** in the sidebar. Choose the destination and **Start chat**, or choose **New project** and **Create & start**. Your unsent draft stays with its previous chat.

Use **Edit project** to rename it, change the brief or update the default for the next time you open a project chat. **Delete project** removes the project's notes, snapshots and project memories. Its chats return to **General**.

![An example project with three conversations, model icons and move buttons](screenshots/project-chats.png)

## Move a conversation

In **Projects → Chats** select the folder beside a conversation. You can also hover over a sidebar conversation or use Tab to focus it. Choose **Move to project**, pick a destination and select **Move chat**. **General** removes the association. **New project** followed by **Create & move** makes a fresh destination. A project name appears under each assigned chat title. Select the stacked model icons as before to see the models used.

For keyboard navigation, **Expand sidebar** returns focus to the sidebar. Use **Tab** to reach the folder for the chat you want to move. **Escape** closes the destination picker without moving it. After a sidebar move, focus returns to that chat’s folder.

If you already have a chat open, select the destination project and choose **Move current chat here**. Review the destination and choose **Move chat**. The chat reopens with its unsent draft. If you switch projects or open another editor before the move finishes, Aether leaves that new view open.

Moving a different conversation keeps the open chat, its draft and chosen references in place. Moving the active chat turns off local and cloud conversation context and clears pending references. Earlier replies and the draft stay with the moved chat. Wait for an in-progress reply to finish before moving its chat.

**Moving chat** means the change is still being saved. You can edit the draft or use another chat. Wait for the move to finish before sending or using Voice in that conversation. Closing the picker after choosing **Move chat** leaves the approved move in progress. If you move the chat or change one-time references while a cloud approval is pending, check the current draft and approve it again.

## Add references

- **Add note** saves plain text in this project.
- In [Agents](agents.md#save-a-task-or-draft-to-a-project), choose **Save to project** beside a task or completed draft. Choose the destination and review the copy before choosing **Save note**. Selecting a passage first keeps just that passage.
- **Add file** opens a local chooser for one UTF-8 `.txt`, `.md` or `.markdown` file. Review or edit the text, then choose **Save snapshot**. The snapshot is independent of the original file. Changes to either copy stay there. No folders are watched. Embedded markup and links are treated as text.
- Select a saved title to edit its copy. **Use in Studio** opens an editable image or speech draft. An existing Studio prompt is shown before you append text or explicitly confirm replacement. Check your engine, settings and any starting image before generating. Removing the original note later leaves the Studio draft unchanged.

## Include something once

1. In Assistant, choose the folder icon, **Project & memory**. Check the brief, notes, files or approved memories for this typed message. A project's records stay out of prompts until selected. The chat bubble beside a record starts a new chat with that record suggested for review.
2. Expand **Preview exact added text**. The selected text is quoted as reference material. Aether excludes project names and filenames from the added text. Check for names or sensitive information in the content itself.
3. Leave **Allow cloud review for these items** off for local use. If you want a cloud model to receive the text, check it for this selection. Changing the selected records resets the checkbox.
4. Choose **Apply once**. The composer shows the number of references and whether cloud review is allowed. Use **Remove references** to clear them.
5. Send your message. Cloud requests still need review and approval. Canceling keeps the draft and choices available. Sending, switching chats or editing a chosen record clears the selection.

The reference block stays out of the stored user message. Model replies can quote the material and may appear in chat history, later local conversation context or [Cloud context](privacy.md#earlier-messages-in-assistant) if you turn it on. If you edited a cloud request during its review, Cloud context repeats that whole approved copy, references included. Clear or delete any copies you no longer want. A local service can have its own storage and network access. See [Network isolation](isolation.md).

## Approve or forget a memory

Choose **Add memory** or highlight part of a completed answer and select **Save excerpt to memory**. Check the words and choose **General** or a single project. **Approve & save** stores only the reviewed memory. Aether does not infer or add memories on its own.

Open the memory to edit it or change where it is available. **Forget memory** removes that record. It cannot retract earlier messages, provider copies, Studio drafts or information already quoted by a model.

## Limits

Each session or protected profile supports 16 projects, 24 notes or snapshots per project and 64 approved memories in total. Names use up to 64 characters, briefs up to 2,400 and memories up to 800. Each note or snapshot holds at most 32 KiB of UTF-8 text. All records share 256 KiB including their metadata. A Studio handoff accepts up to 4,000 characters.

The complete prompt, including references and response instructions, must fit 32,768 characters. The managed GGUF runtime allows 6,000 by default and more with a [longer context](models.md#context-and-answer-length). Shorten a copy or select fewer references if needed. The model may have a smaller token limit.
