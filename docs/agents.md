# Agents

Open **Agents** in the assistant sidebar. In the Full edition, enter the assistant from the planner first. A workspace is a set of editable text roles. You decide which role runs, which model it uses, and what it receives.

![A local map of editable roles](screenshots/agents-map.png)

## Try a two-role draft

1. Select **Planner** and choose a provider and model. Choose a downloaded GGUF directly, start and test it first in **Model library**, or scan a running local service. Cloud providers require cloud access and a session key. Choose **Manage models in Privacy & keys** to add an eligible cloud chat model ID.
2. Enter a task, such as “Propose an outline for a neighborhood newsletter.” Expand **Review exact prompt** to see the name, instructions and task together. Choose **Generate draft**.
3. Select part of the answer and choose **Hand off**. With no selection the entire visible answer appears for review. Choose **Reviewer**, edit the text, then select **Add to prompt**. This appends to the receiver's existing task and draws a directional link. You can edit it again before generating.
4. Choose a model for the reviewer, add a question and review the prompt. Each cloud generation asks for separate confirmation with the exact text and destination. A handoff does not contact a model.

Each role keeps its own model choice and reasoning effort for the session. The tested active GGUF can stream directly. A different downloaded model uses a temporary worker after the same memory check and approval as [Committee](committee.md). You may be asked to stop an active model before running the selected one. Aether unloads temporary workers after use. The model picker enables the effort slider for supported models. **Default** leaves reasoning settings to the provider or local engine. Higher settings can take longer and increase costs. A handoff keeps the receiver’s existing model and effort.

Each role keeps one task and its latest completed reply. A successful retry replaces that reply. A stopped request leaves the previous reply available. The task holds up to 30,000 characters, role instructions up to 1,500, and the displayed reply up to 64,000. The complete request, including custom instructions, allows up to 32,768 characters. The managed GGUF worker allows 6,000 by default and more with a [longer context](models.md#context-and-answer-length). Models can have smaller context limits. Check suggestions against your own sources before using them.

Use **Obsidian note** to review a single excerpt before adding it to the task. Select a passage of the answer or leave it unselected for the full text. **Use in chat** and **Email draft** open unsent drafts. **Save to Obsidian** opens a [new note for review](vault.md#save-a-new-note).

## Save a task or draft to a project

![Choose an existing project or create a new project before reviewing the note](screenshots/agent-project.png)

1. Select text in **Task** or in the completed draft. Leave the selection empty to copy the whole field. For more than 32 KiB of UTF-8 text, select a shorter passage.
2. Choose **Save to project** beside that field. Choose a destination and **Review note**, or use **New project** and **Create & review**. Creating the project leaves it empty until you save the note.
3. Give the note a title. Check the exact text, edit it if needed and choose **Save note**. The original stays in Agents. The open chat, its project and any pending references stay as they were.

Only the reviewed text and your title go into the note. Check for private information within that text. Aether adds no Activity notes, instructions, model settings or history. Saving never contacts a model. Open [Projects](projects.md#add-references) to edit or remove the copy. Clearing the agent leaves that copy in place.

In Standard, notes last until you clear the session, switch profiles or close Aether. Start in a protected profile to keep notes across sessions. To transfer a note with its project, check that note in **Export project**.

## Follow tasks as they run

![An active analyst, a completed planner draft and a personal note](screenshots/agent-activity.png)

Select **Activity** beside **Map** and **Canvas** to see agents from every workspace. Each row shows the agent’s current assignment or, when idle, its role instructions. Working agents appear first. Filter by status or workspace, or search by name, task, visible role instructions, model or personal note. **Open agent** goes back to that role’s task, model and latest draft. Select **Stop** to request cancellation. A previous draft stays available if a new run stops.

- A pencil beside **Open agent** lets you add or edit a personal note. Press **Escape** to cancel. After saving or canceling, keyboard focus returns to the pencil. If the row no longer matches your filter, focus returns to search. Save an empty note to remove it. Notes are local reminders and never enter model prompts, handoffs or search outside this page.
- **Awaiting approval** means you still need to review the request. **Task ready** means the agent has a task you can start manually. **Draft ready** means its latest draft matches the current task. Check **Stopped** and **Check task** for tasks that need attention.
- If you change the task, model or effort, the Canvas card shows the current assignment. Open the agent to find the previous response under **Earlier draft** with the model that wrote it. Generating another reply replaces that draft when the new reply is ready.
- Select the **clock** in the main window header for a quick look at active operations without leaving a page. The count is the number of started operations, including work in other tools. A batch of downloaded models can run as one operation. A comparison may start several separate operations. The summary omits model names, prompts and outputs. Choose **Show agent and workspace names** to reveal role and workspace names until you close the summary. This also protects blind comparisons.
- **Recent activity** keeps up to 40 outcomes and elapsed times in memory. **Clear recent** only empties this list. Clearing the agent’s text removes its note and matching activity. Locking or clearing the workspace and closing Aether remove the activity list and notes.

Activity follows work started in the current desktop session. Background Inbox refreshes, external programs, jobs already running in another application and developer reviews are outside its scope. Leaving a page may stop that tool's work. The header clock keeps the current page open. Cancelling a cloud call cannot recall information already sent.

## Organize the workspace

- **Map** groups roles by color around the workspace name. Select a role for its profile. **Edit connections** draws or removes outgoing arrows. Arrows only show relationships and suggest a handoff destination.
- **Canvas** shows the same roles as cards. Drag a card to move it, or choose **Arrange cards** to restore a grid. Drag the background to pan. Use the wheel or zoom buttons, click the percentage for 100%, or choose **Fit workspace**.
- Use **Tab** or **Shift+Tab** to reach a role, then **Enter** to open its profile. On narrow screens, Tab skips controls covered by the profile. **Escape** closes it and returns focus to the role.
- **Generate draft** changes to **Stop** while the agent is working. You can review the task, open **Activity** or switch agents without a completed draft pulling you back. If you reopen a running agent, your text selection and the expanded prompt stay in place as the draft finishes.
- From **Generate again**, press **Shift+Tab**, then **Enter** on **Read draft** to jump straight to the reply. Select a passage before using a draft action to share only that passage.
- With keyboard focus on the workspace, use arrow keys to pan, `+` or `-` to zoom, and `0` to fit. Arrow keys move a focused canvas card. Hold Shift for larger steps.
- Open the workspace name to switch, add, rename or delete a workspace. Each session allows eight workspaces with twelve roles each. Start empty or with five editable roles. **Edit agent** changes the name, symbol, color and instructions, and includes a delete action.

## Privacy

The Agents view keeps roles, personal notes, prompts, links, activity and replies in app memory. **Privacy & keys → Clear session** or closing Aether removes the workspace. To clear one task and reply, use the trash button beside generation. This leaves text you already handed to another agent in that agent's task.

**Review exact prompt** shows the current role, task and any enabled custom instructions for this destination. Saving **Custom instructions** for the first time enables them for all models by default. Uncheck **Apply to cloud models too** and save to limit them to local models. Cloud requests still need approval each time. The shared instructions stay on your device after clearing a session until you delete them.

Other roles, chat history and files are excluded unless you expressly add their text. Agents cannot run commands, read your files, access a terminal or trigger other roles. Treat model replies as untrusted text and review handoffs for private information. Copying a draft places it on your system clipboard when available.

Local engines and cloud providers can have their own network access, retention and billing policies. Stopping a request or clearing your session cannot retract data already sent. Choose a local model with network isolation when external traffic must be blocked.
