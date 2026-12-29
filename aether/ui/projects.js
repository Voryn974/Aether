import {
  $,
  btn,
  tool,
  box,
  stack,
  row,
  heading,
  title,
  spacer,
  chip,
  hint,
  section,
  make,
  toast,
  problem,
  confirmAction,
  closeModal,
  para,
  select,
  field,
  modal,
  commitButton,
} from "./kit.js";
import { icon } from "./icons.js";
import { chatModels, modelStack } from "./chat-models.js";
import { promptLimit } from "./members.js";
import {
  availableDefault,
  moveConversation,
  projectModelLabel,
  readSnapshot,
  referenceItems,
  referencePrefix,
} from "./project-context.js";
import { projectEditor, sourceEditor, memoryEditor, contextEditor } from "./project-forms.js";
import { projectTransfer } from "./project-transfer.js";
import { transcripts } from "./transcripts.js";

const empty = () => ({ revision: "", projects: [], memories: [], protected: false });
const count = (n, noun) => n + " " + noun + (n === 1 ? "" : "s");

export function initProjects(ctx) {
  const { root } = ctx;
  let data = empty(),
    session = 0;
  let active = "",
    view = "",
    chosen = [],
    allowCloud = false;
  let applied = null;
  // A project round trip can end on the same ID with different one-use
  // references. Keep pending approvals bound to the original selection.
  let contextVersion = 0;
  let selectedFile = "";
  // Follow the conversation, even when its move dialog was dismissed or
  // another conversation became active before protected storage responded.
  let moving = null;
  let deleting = false;
  const isMoving = (chat) => !!moving && moving === chat;
  const project = (id) => data.projects.find((entry) => entry.id === id);
  const titleFor = (id) => project(id)?.title || "No project";
  const chatScope = (chat) => project(chat.project)?.id || "";
  const selectedLink = ".project-link[aria-pressed=true]";
  const storage = () =>
    hint(
      data.protected
        ? "Saved inside this protected profile. Choose what to share for each message."
        : "Session only. Clearing the session or closing Aether removes these records.",
    );

  async function load() {
    const ticket = session;
    const snapshot = await ctx.api("projects");
    if (ticket !== session) return;
    data = snapshot;
    indicator();
  }

  function clearSession() {
    session++;
    root.replaceChildren();
    if (!data.protected) data = empty();
    active = view = "";
    applied = null;
    selectedFile = "";
    moving = null;
    deleting = false;
    consume();
  }

  async function recoverAfterClear() {
    // An unsent first turn may have no conversation record yet. Keep its
    // destination only if the service still has it. Never restore approvals.
    const previous = active;
    clearSession();
    const ticket = session;
    await load();
    if (ticket === session && project(previous)) {
      active = view = previous;
      indicator();
    }
  }

  function consume() {
    contextVersion++;
    chosen = [];
    allowCloud = false;
    indicator();
  }

  function selectProject(id, { sameChat = false } = {}) {
    const entry = project(id);
    const previous = active;
    active = view = entry?.id || "";
    // Reopening the active chat restores its default model. Keep the pending
    // references only for this exact conversation and project.
    if (!sameChat || previous !== active) consume();
    else indicator();
    selectedFile = "";
    if (entry?.model) {
      applied = availableDefault(ctx, entry.model);
      if (applied?.provider === "llama") selectedFile = entry.model.model;
      ctx.applyModel(applied);
      if (!applied) toast("Project default unavailable. Connect or start it, or choose a model.");
    } else {
      if (applied && ctx.selected().includes(applied)) ctx.applyModel(null);
      applied = null;
    }
  }

  function indicator() {
    const bar = $("project-context");
    if (isMoving(ctx.current())) {
      const status = hint("Moving chat. Wait to send.");
      status.setAttribute("role", "status");
      bar.hidden = false;
      bar.replaceChildren(status);
      return;
    }
    bar.hidden = !active && !chosen.length;
    bar.replaceChildren();
    if (bar.hidden) return;
    const label = btn(
      make("span", "truncate", active ? titleFor(active) : "General memory"),
      "folder",
      () => chooseContext(),
      "reference-label",
    );
    label.title = "Choose references for this message";
    label.setAttribute("aria-label", label.title + " · " + label.textContent);
    label.setAttribute("aria-haspopup", "dialog");
    bar.append(label);
    if (chosen.length) {
      bar.append(
        chip(
          count(chosen.length, "item") + " · " + (allowCloud ? "Cloud review" : "Local only"),
          allowCloud ? "warn" : "good",
        ),
        tool("Remove references", "close", () => {
          consume();
          $("project-picker").focus();
        }),
      );
    } else bar.append(hint("No references"));
  }

  function chooseContext(suggested = "") {
    if (isMoving(ctx.current())) return toast("Wait for this chat to finish moving.");
    const revision = data.revision;
    const scope = active;
    contextEditor({
      project: project(active),
      items: referenceItems(data, active),
      chosen: suggested ? [suggested] : chosen,
      allowCloud: !suggested && allowCloud,
      limit: Math.min(32768, ...ctx.selected().map((target) => promptLimit(target.provider))),
      apply(ids, cloud) {
        if (scope !== active || data.revision !== revision) {
          consume();
          return;
        }
        contextVersion++;
        chosen = ids;
        allowCloud = ids.length > 0 && cloud;
        indicator();
      },
      manage() {
        view = active;
        ctx.go("projects");
      },
    });
  }
  $("project-picker").onclick = () => chooseContext();

  function prepare(prompt, cloud) {
    if (
      applied?.provider === "llama" &&
      ctx.selected().includes(applied) &&
      (ctx.state.running?.status !== "tested" || ctx.state.running.id !== selectedFile)
    ) {
      ctx.applyModel(null);
      toast("The project’s downloaded model changed. Choose a model before sending.");
      return null;
    }
    if (!chosen.length) return prompt;
    const entries = referenceItems(data, active).filter((item) => chosen.includes(item.id));
    if (entries.length !== chosen.length) {
      consume();
      toast("Your references changed. Choose them again.");
      return null;
    }
    if (cloud && !allowCloud) {
      chooseContext();
      toast(
        "These references are local only. Select local models or allow cloud review and send again.",
      );
      return null;
    }
    return referencePrefix(entries) + prompt;
  }

  async function save(request, { keepView = false, creatingFor = null } = {}) {
    if (moving && moving !== creatingFor) throw new Error("Wait for the chat move to finish.");
    const ticket = session;
    const editor = $("dialogbody").firstChild;
    const prior = document.activeElement;
    const result = await ctx.api("project-change", {
      ...request,
      revision: data.revision,
      confirm: true,
    });
    if (ticket !== session) return;
    const removed = request.op === "delete-project";
    const detached = removed ? ctx.chats().filter((chat) => chat.project === result.id) : [];
    data = result.data;
    const owner = $("dialog").open && $("dialogbody").firstChild === editor;
    if (owner && !keepView && request.op === "save-project") view = result.id;
    if (owner && request.op === "approve-memory") view = request.project;
    if (removed) {
      // A confirmed delete can finish after the user selects another project.
      // Reset Assistant if needed, without taking over the newer selection.
      const browsing = view;
      for (const chat of detached) chat.project = "";
      if (active === result.id) selectProject("");
      view = browsing === result.id ? "" : browsing;
    }
    const reset = chosen.includes(request.id);
    if (reset) consume();
    else indicator();
    if (owner) closeModal();
    if (removed || request.op === "save-project") ctx.refreshSessions();
    if (ctx.active() === "projects") {
      const restore = owner || (root.contains(prior) && prior === document.activeElement);
      const keepSelection = root.querySelector(selectedLink) === document.activeElement;
      draw();
      if ((restore || keepSelection) && !$("dialog").open) {
        const record =
          restore &&
          Array.from(root.querySelectorAll(".project-record")).find(
            (button) => button.dataset.reference === result.id,
          );
        (record || root.querySelector(selectedLink))?.focus();
      }
    }
    const message = {
      "delete-project": "Project deleted. Its chats are now unassigned.",
      "save-project": "Project saved.",
      "save-source": "Reference saved.",
      "delete-source": "Reference removed.",
      "approve-memory": "Memory saved. Choose it in Project & memory when needed.",
      "forget-memory": "Memory forgotten.",
    }[request.op];
    if (!$("dialog").open) toast(message + (reset ? " Choose your references again." : ""));
    if (detached.length) {
      try {
        await ctx.associationChanged?.(detached);
      } catch {
        toast(
          "Project deleted. Chat links could not be saved. Chats without a project open in General.",
        );
      }
    }
    // The editor may have been dismissed while the native store was saving.
    // Keep the approved change, but never navigate on behalf of a stale dialog.
    return owner ? result.id : undefined;
  }

  function editorSave(options) {
    const snapshot = data;
    return (request) => {
      if (data !== snapshot) throw new Error("Projects changed. Reopen this item before saving.");
      return save(request, options);
    };
  }

  async function remove(request, label, explanation, action = "Delete") {
    if (moving) return toast("Wait for the chat move to finish.");
    const revision = data.revision;
    if (await confirmAction(label, para(explanation), action, "danger")) {
      if (revision !== data.revision) return toast("Projects changed. Review the latest version.");
      if (request.op !== "delete-project") return save(request);
      // A delete also moves every affected chat to General. Don't start a
      // competing move until those associations have finished saving.
      if (deleting) return toast("Wait for the project deletion to finish.");
      const ticket = session;
      deleting = true;
      try {
        await save(request);
      } finally {
        if (ticket === session) deleting = false;
      }
    }
  }

  async function moveHere(id) {
    const chat = ctx.current();
    if (chat && moving) return toast("Wait for the current move to finish.");
    if (chat?.pending.length) return toast("Wait for this reply to finish before moving the chat.");
    const label = id ? "Move to “" + titleFor(id) + "”?" : "Remove from project?";
    if (
      !(await confirmAction(
        label,
        para(
          "The current chat and its draft move together. Earlier replies stay in the chat. Local conversation context and your chosen references will be turned off.",
        ),
        "Move chat",
      ))
    )
      return;
    if (chat !== ctx.current() || (id && !project(id))) return;
    if (chat) {
      try {
        await move(chat, id, { openChat: true });
      } catch (error) {
        toast(error.message);
      }
      return;
    }
    ctx.disableHistory();
    selectProject(id);
    ctx.go("chat");
  }

  function chatLabel(chat) {
    const label = make("span", "chat-label", make("span", "truncate", chat.name));
    const entry = project(chat.project);
    if (entry)
      label.append(
        make("span", "chat-project", icon("folder", 11), make("span", "truncate", entry.title)),
      );
    return label;
  }

  async function move(chat, id, { openChat = false, create = null } = {}) {
    if (moving) throw new Error("Wait for the current move to finish.");
    if (deleting) throw new Error("Wait for the project deletion to finish.");
    if (chat.discarding || !ctx.chats().includes(chat)) throw new Error("Chat no longer available.");
    if (chat.pending.length) throw new Error("Wait for this reply to finish before moving the chat.");
    const ticket = session;
    const origin = root.querySelector(".project-overview");
    moving = chat;
    try {
      if (ctx.current() === chat) indicator();
      if (create) {
        id = await create();
        // Closing the project editor before its write completes cancels the
        // follow-up move, as it does for Create & start.
        if (!id || ticket !== session) return;
      }
      await moveConversation(
        ctx,
        chat,
        id,
        (scope) => ticket === session && (!scope || !!project(scope)),
      );
      if (ticket !== session) return;
      // Protected history may finish saving after another page or editor opens.
      // Keep the approved move without taking over the newer selection.
      const samePage = ctx.active() === "projects" && origin?.isConnected;
      const current = ctx.current() === chat;
      if (current) {
        const browsing = view;
        ctx.disableHistory();
        selectProject(id);
        if (!samePage && ctx.active() === "projects") view = browsing;
      }
      ctx.refreshSessions();
      if (openChat && current && samePage && !document.querySelector("dialog[open]")) {
        ctx.go("chat");
      } else if (ctx.active() === "projects") {
        const keepSelection = root.querySelector(selectedLink) === document.activeElement;
        draw();
        if (keepSelection) root.querySelector(selectedLink)?.focus();
      }
      return id;
    } catch (error) {
      if (create && id) throw new Error("Project created. " + error.message);
      throw error;
    } finally {
      if (ticket === session) {
        moving = null;
        if (ctx.current() === chat) indicator();
      }
    }
  }

  function destination(chat = null, fromProject = false) {
    if (chat && moving) return toast("Wait for the current move to finish.");
    if (chat?.pending?.length) return toast("Wait for this reply to finish before moving the chat.");
    const current = chat && ctx.current() === chat;
    const revision = data.revision;
    const page = ctx.active();
    function restoreFocus() {
      if ($("dialog").open || ctx.active() !== page) return;
      if (fromProject) root.querySelector(selectedLink)?.focus();
      else {
        const index = ctx.chats().indexOf(chat);
        $("sessions").querySelectorAll(".session-move")[index]?.focus();
      }
    }
    const next = chat
      ? {
          label: "Create & move",
          detail: "Move “" + chat.name + "” and its draft to this new project.",
          run: (id) => {
            if (!$("dialog").open) toast("Chat moved to “" + titleFor(id) + "”.");
            if (document.activeElement === document.body) restoreFocus();
          },
        }
      : {
          label: "Create & start",
          detail: "Open a new chat in this project. Any unsent draft stays in its original chat.",
          run: ctx.start,
        };
    const create = () => {
      const persist = editorSave({ creatingFor: chat, keepView: !!chat });
      const submit = chat
        ? (request) => move(chat, "", { create: () => persist(request) })
        : persist;
      projectEditor(ctx, null, submit, storage, next);
    };
    if (!data.projects.length && !chat) return create();
    const list = data.projects.map((item) => [item.id, item.title]);
    if (chat) list.unshift(["", "General · no project"]);
    const menu = select(list, chat ? chatScope(chat) : active || view);
    const add = btn("New project", "plus", create);
    const run = commitButton(chat ? "Move chat" : "Start chat", chat ? "folder" : "plus", async () => {
      const id = menu.value;
      if (revision !== data.revision || (id && !project(id)))
        throw new Error("Projects changed. Choose again.");
      if (!chat) return ctx.start(id);
      menu.disabled = add.disabled = true;
      try {
        await move(chat, id);
      } finally {
        menu.disabled = add.disabled = false;
      }
      if (menu.closest("dialog[open]")) {
        closeModal();
        toast("Chat moved to “" + (id ? titleFor(id) : "General") + "”.");
        restoreFocus();
      }
    });
    menu.onchange = () => {
      run.disabled = !!chat && (chat.project || "") === menu.value;
    };
    menu.onchange();
    modal(
      chat ? "Move to project" : "New project chat",
      stack(
        chat ? heading(chat.name) : null,
        field("Destination", menu),
        hint(
          chat
            ? current
              ? "This chat and its draft move together. Earlier turns stay in the chat. Moving turns off local conversation context and clears one-time references."
              : "This chat and its draft move together. The open chat and its draft stay where they are."
            : "Choose a project for your new conversation. The current draft stays in its original chat.",
        ),
      ),
      [add, btn("Cancel", null, closeModal), run],
    );
    menu.focus();
  }

  $("new-project-chat").onclick = () => destination();

  function moveButton(chat, fromProject = false) {
    const button = tool("Move to project", "folder", () => destination(chat, fromProject));
    button.classList.add("session-move");
    button.setAttribute("aria-label", "Move to project · " + chat.name);
    button.setAttribute("aria-haspopup", "dialog");
    return button;
  }

  function saveAgentNote(text, kind, selected) {
    const snapshot = data;
    const description = selected ? "Selected " + kind + " text" : "Entire " + kind;
    const noteStorage = () =>
      hint(
        data.protected
          ? "Notes stay in this encrypted profile across sessions. Nothing is sent to a model."
          : "Standard · Session only. Switching profiles, clearing this session or closing Aether removes the note.",
      );
    function review(id) {
      const entry = project(id);
      if (!entry || ctx.active() !== "agents") return;
      sourceEditor(entry, { kind: "note", text }, editorSave(), () =>
        stack(
          hint(description + " · Only the title and text above will be saved. The original stays in Agents."),
          noteStorage(),
        ),
      );
    }
    function create() {
      if (data !== snapshot) return toast("Projects changed. Choose a destination again.");
      projectEditor(ctx, null, editorSave({ keepView: true }), noteStorage, {
        label: "Create & review",
        detail: description + " · Create a project first. You’ll review and save the note separately.",
        run: review,
      });
    }
    if (!data.projects.length) return create();
    const menu = select([
      ["", "Choose a project…"],
      ...data.projects.map((entry) => [entry.id, entry.title]),
    ]);
    menu.id = "ag-project-destination";
    for (const option of menu.options) {
      if (project(option.value)?.sources.length >= 24) {
        option.disabled = true;
        option.textContent += " · 24 of 24 notes and files";
      }
    }
    const next = btn(
      "Review note",
      "right",
      () => {
        if (data !== snapshot) return toast("Projects changed. Choose a destination again.");
        if (menu.value) review(menu.value);
      },
      "primary",
    );
    menu.onchange = () => (next.disabled = !menu.value);
    menu.onchange();
    const add = btn("New project", "plus", create);
    add.disabled = data.projects.length >= 16;
    modal(
      "Save to project",
      stack(
        hint(description + " · Choose where to save an editable copy."),
        field("Destination", menu),
        noteStorage(),
      ),
      [add, btn("Cancel", null, closeModal), next],
    );
    menu.focus();
  }

  function memoryButton(answer, panel, chat) {
    const add = tool("Save excerpt to memory", "sparkle", () => {
      if (!ctx.chats().includes(chat)) return;
      const selection = window.getSelection();
      const prose = panel.querySelector(".prose");
      const excerpt =
        prose && selection?.rangeCount && prose.contains(selection.getRangeAt(0).commonAncestorContainer)
          ? selection.toString().trim()
          : "";
      const source = excerpt || answer;
      const memory = { project: chatScope(chat), text: source.length <= 800 ? source : "" };
      memoryEditor(data, memory, editorSave(), storage, memory.text ? "" : source);
    });
    // Preserve a highlighted range when the user clicks this control.
    add.onmousedown = (event) => event.preventDefault();
    return add;
  }

  function chatList(id) {
    const chats = ctx.chats().filter((chat) => chatScope(chat) === id);
    const list = box("project-chats");
    for (const chat of chats) {
      const sources = chatModels(chat.turns);
      const open = btn(
        make("span", "truncate grow", chat.name),
        sources.length ? null : chat.pending?.length ? "clock" : "bubble",
        () => ctx.reopen(chat),
        "project-chat",
      );
      open.append(
        hint(
          chat.pending?.length
            ? "Working"
            : chat.turns.length
              ? count(chat.turns.length, "turn")
              : "Draft",
        ),
        icon("right", 15),
      );
      open.title = chat.name;
      const details = sources.length
        ? modelStack(sources, () => ctx.showChatModels(chat, sources))
        : null;
      list.append(box("project-conversation", details, open, moveButton(chat, true)));
    }
    const moveCurrent =
      id !== active && (ctx.current() || $("prompt").value || !$("attached").hidden)
        ? btn("Move current chat here", "link", () => moveHere(id), "subtle")
        : null;
    return box(
      "project-block project-conversations",
      box("row wrap", heading("Chats"), spacer(), moveCurrent),
      chats.length
        ? list
        : hint(
            id ? "Start a chat to keep it with this project." : "Chats without a project appear here.",
          ),
    );
  }

  // A reply can finish after the user has left Assistant. Refresh only the
  // chat section, leaving their project selection and other editors alone.
  function refreshChats() {
    if (ctx.active() !== "projects") return;
    const old = root.querySelector(".project-conversations");
    if (!old) return;
    const top = old.querySelector(".project-chats")?.scrollTop || 0;
    const next = chatList(view);
    old.replaceWith(next);
    const list = next.querySelector(".project-chats");
    if (list) list.scrollTop = top;
  }

  function chatDeleted(wasCurrent) {
    if (!wasCurrent) return refreshChats();
    const browsing = view;
    selectProject("");
    if (ctx.active() === "projects") {
      // Removing the active conversation resets Assistant to General. Keep
      // browsing the same project and redraw its active marker and chat list.
      view = browsing;
      draw();
    }
  }

  function studio(text) {
    ctx.studio(text);
  }

  function chatTool(scope, item) {
    return tool("Review for a new chat", "bubble", () => {
      ctx.start(scope);
      chooseContext(item.id);
    });
  }

  function sourceList(entry) {
    const file = make("input");
    Object.assign(file, { type: "file", accept: ".txt,.md,.markdown", hidden: true });
    file.onchange = async () => {
      const selected = file.files[0];
      if (!selected) return;
      const ticket = session;
      try {
        const snapshot = await readSnapshot(selected);
        if (ticket === session && file.isConnected && file.files[0] === selected && !$("dialog").open)
          sourceEditor(entry, snapshot, editorSave(), storage);
      } catch (error) {
        if (ticket === session && file.isConnected) problem(error);
      } finally {
        if (file.files[0] === selected) file.value = "";
      }
    };
    const list = box(
      "project-block",
      box(
        "row wrap",
        heading("Notes & files"),
        spacer(),
        btn("Add note", "plus", () => sourceEditor(entry, { kind: "note" }, editorSave(), storage)),
        file,
        btn("Add file", "clip", () => file.click()),
      ),
    );
    if (!entry.sources.length)
      list.append(
        hint(
          "Add a note or a UTF-8 .txt or Markdown snapshot up to 32 KiB. Files are copied only after review.",
        ),
      );
    for (const source of entry.sources) {
      const open = btn(
        make("span", "truncate", source.title),
        source.kind === "file" ? "file" : "book",
        () => sourceEditor(entry, source, editorSave(), storage),
        "project-record grow",
      );
      open.title = "Review or edit “" + source.title + "”";
      open.dataset.reference = source.id;
      const del = tool("Delete " + source.title, "trash", () =>
        remove(
          { op: "delete-source", id: source.id, project: entry.id },
          "Delete this reference?",
          "Remove “" +
            source.title +
            "” from the project. Original files and earlier chats stay unchanged.",
        ),
      );
      list.append(
        box(
          "project-entry row",
          open,
          chatTool(entry.id, source),
          tool("Use in Studio", "shapes", () => studio(source.text)),
          del,
        ),
      );
    }
    return list;
  }

  function memoryList(id) {
    const records = data.memories.filter((m) => m.project === id);
    const list = box(
      "project-block",
      box(
        "row wrap",
        heading(id ? "Project memory" : "General memory"),
        spacer(),
        btn("Add memory", "plus", () => memoryEditor(data, { project: id }, editorSave(), storage)),
      ),
      hint(
        id
          ? "Available in this project. Choose a memory in Assistant to include it once."
          : "Available across projects. Each memory needs your approval to save and a separate choice to use.",
      ),
    );
    for (const [index, memory] of records.entries()) {
      const open = btn(
        make("span", "memory-text", memory.text),
        null,
        () => memoryEditor(data, memory, editorSave(), storage),
        "project-record grow",
      );
      open.dataset.reference = memory.id;
      open.setAttribute("aria-label", "Review memory " + (index + 1) + " · " + memory.text.slice(0, 80));
      list.append(
        box(
          "project-entry row",
          open,
          chatTool(id, memory),
          tool("Edit memory", "edit", () => memoryEditor(data, memory, editorSave(), storage)),
          tool("Forget memory", "trash", () =>
            remove(
              { op: "forget-memory", id: memory.id },
              "Forget this memory?",
              "This removes the saved memory. Prior replies, other copies and information already sent to providers remain unchanged.",
              "Forget",
            ),
          ),
        ),
      );
    }
    return list;
  }

  function sidebar() {
    const list = box("project-nav", title("Workspace"));
    for (const entry of [{ id: "", title: "General" }, ...data.projects]) {
      const control = btn(
        make("span", "truncate", entry.title),
        entry.id ? "folder" : "sparkle",
        () => {
          view = entry.id;
          draw();
          root.querySelector(".project-nav [aria-pressed=true]")?.focus({ preventScroll: true });
        },
        "project-link",
      );
      control.title = entry.title;
      control.setAttribute("aria-pressed", String(entry.id === view));
      if (active === entry.id) {
        control.title += " · Active in Assistant";
        control.setAttribute("aria-current", "true");
        control.append(make("span", "project-active"));
      }
      list.append(control);
    }
    return list;
  }

  function transfer(entry = null) {
    if (moving) return toast("Wait for the chat move to finish.");
    const ticket = session;
    projectTransfer(
      ctx,
      data,
      entry,
      () => session === ticket,
      (result, visible) => {
        data = result.data;
        if (visible) view = result.id;
        // Keep the current draft, active project and one-turn reference selection intact.
        ctx.chats().unshift(...result.chats.map(transcripts.recover));
        ctx.refreshSessions();
        if (ctx.active() !== "projects") return;
        const currentLink = ".project-link[aria-pressed=true]";
        const restore = visible || root.querySelector(currentLink) === document.activeElement;
        draw();
        if (restore && !document.querySelector("dialog[open]"))
          root.querySelector(currentLink)?.focus();
      },
    );
  }

  function overview(entry) {
    if (!entry)
      return box(
        "project-overview stack",
        row(
          icon("sparkle"),
          heading("General"),
          spacer(),
          btn("New chat", "plus", () => ctx.start(""), "primary"),
        ),
        hint("Start a project to group chats, choose a model and keep reference material together."),
      );
    const target = entry.model;
    const model = hint(
      projectModelLabel(ctx, target) +
        (target?.effort && target.effort !== "default" ? " · " + target.effort + " effort" : ""),
    );
    if (target && !availableDefault(ctx, target))
      model.append(
        make("span", "warn", " · Unavailable. Connect or start this model before using the default."),
      );
    const edit = tool("Edit project", "edit", () => projectEditor(ctx, entry, editorSave(), storage));
    const del = tool("Delete project", "trash", () =>
      remove(
        { op: "delete-project", id: entry.id },
        "Delete “" + entry.title + "”?",
        "Delete this project, its notes, file snapshots and project memories. Its chats move to General. Original files and general memories stay unchanged.",
      ),
    );
    const panel = box(
      "project-overview stack",
      box(
        "row wrap",
        icon("folder"),
        heading(entry.title),
        spacer(),
        edit,
        del,
        btn("New project chat", "plus", () => ctx.start(entry.id), "primary"),
      ),
      model,
    );
    if (entry.brief)
      panel.append(
        box(
          "project-brief",
          make("div", "reference-excerpt", entry.brief),
          btn("Use in Studio", "shapes", () => studio(entry.brief), "subtle"),
        ),
      );
    else panel.append(hint("Add an optional brief in Edit project."));
    panel.append(
      box(
        "row wrap",
        box(
          "grow",
          hint("Use the folder icon in Assistant to include references for one message."),
        ),
        btn("Export project", "download", () => transfer(entry)),
      ),
    );
    return panel;
  }

  function draw() {
    const entry = project(view);
    if (!entry) view = "";
    const content = stack(overview(entry));
    if (entry) content.append(sourceList(entry));
    content.append(memoryList(view), chatList(view));
    root.replaceChildren(
      box(
        "page stack",
        section(
          "Projects & memory",
          data.protected
            ? "Saved in your protected profile. Nothing is included in a message automatically."
            : "Session only. Clearing this session or closing Aether removes projects and memories.",
          box(
            "row wrap pt-buttons",
            btn("Open transfer", "folder", () => transfer()),
            btn(
              "New project",
              "plus",
              () => projectEditor(ctx, null, editorSave(), storage),
              "primary",
            ),
          ),
        ),
        box("project-grid", sidebar(), content),
      ),
    );
  }

  function search(query) {
    const term = query.trim().toLowerCase();
    if (!term) return [];
    const matches = (...texts) => texts.some((text) => text.toLowerCase().includes(term));
    const results = [];
    const visit = (id) => {
      view = id;
      ctx.go("projects");
    };
    for (const item of data.projects) {
      if (matches(item.title, item.brief))
        results.push({ title: item.title, detail: "Project", open: () => visit(item.id) });
      for (const source of item.sources)
        if (matches(source.title, source.text))
          results.push({
            title: source.title,
            detail: "Reference · " + item.title,
            open: () => {
              const entry = project(item.id);
              const current = entry?.sources.find((record) => record.id === source.id);
              if (!current) return;
              visit(entry.id);
              sourceEditor(entry, current, editorSave(), storage);
            },
          });
    }
    for (const [i, memory] of data.memories.entries())
      if (matches(memory.text))
        results.push({
          title: "Approved memory " + (i + 1),
          detail: memory.project ? titleFor(memory.project) : "General",
          open: () => {
            const current = data.memories.find((record) => record.id === memory.id);
            if (!current) return;
            visit(current.project);
            memoryEditor(data, current, editorSave(), storage);
          },
        });
    return results;
  }
  return {
    open: draw,
    load,
    clearSession,
    recoverAfterClear,
    prepare,
    consume,
    selectProject,
    getProject: () => active,
    getContextVersion: () => contextVersion,
    isMoving,
    hasReferences: () => chosen.length > 0,
    chatLabel,
    refreshChats,
    chatDeleted,
    moveButton,
    saveAgentNote,
    titleFor,
    memoryButton,
    search,
  };
}
