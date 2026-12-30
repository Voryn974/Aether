// A role is a prompt template, a model choice and one in-memory reply.
// Links are a visual aid only. No action traverses them to start another job.
import {
  $,
  make,
  box,
  row,
  stack,
  heading,
  title,
  para,
  hint,
  spacer,
  btn,
  tool,
  field,
  input,
  select,
  options,
  notice,
  toast,
  modal,
  closeModal,
  confirmAction,
  commitButton,
  editArea,
  cutOffNotice,
} from "./kit.js";
import { icon } from "./icons.js";
import { agentTasks } from "./agent-tasks.js";
import { releaseApprovals } from "./sharing.js";
import { makeEffort } from "./effort.js";
import { approveMembers, createRun, getMembers } from "./members.js";
import { promptLimit } from "./chat-limits.js";

const templates = [
  ["Planner", "Break the task into practical steps. Highlight dependencies, constraints and decisions."],
  [
    "Analyst",
    "Examine the supplied information. Compare alternatives and distinguish evidence from assumptions.",
  ],
  ["Writer", "Draft clear, engaging text for the audience in the task. Preserve the supplied facts."],
  [
    "Reviewer",
    "Check the text for gaps, inconsistencies and unsupported statements. Recommend precise revisions.",
  ],
  [
    "Designer",
    "Propose a compelling visual direction. Explain layout, hierarchy, color and accessibility choices.",
  ],
];
const emblems = [
  ["Sky", "calendar"],
  ["Mint", "chart"],
  ["Amber", "edit"],
  ["Violet", "check"],
  ["Rose", "shapes"],
  ["Cyan", "code"],
  ["Orchid", "sparkle"],
  ["Lime", "bolt"],
];
const limit = 12,
  taskLimit = 30000;
const clamp = (x, a, b) => Math.max(a, Math.min(x, b));
const amount = (n) => n + " agent" + (n === 1 ? "" : "s");
const effortLabel = (value) => (value === "default" ? "" : " · " + value + " effort");
const badge = (role) => box("ag-badge ag-c" + role.tone, icon(emblems[role.tone][1], 22));
const rolePrompt = (role) => `Role: ${role.name}\n${role.brief.trim()}\n\nTask:\n${role.task.trim()}`;
const newCamera = () => ({ zoom: 1, x: 0, y: 0, auto: true });
const worldLimit = 1800;

function vector(tag, attrs, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  node.append(...children);
  return node;
}

function grid(roles) {
  const columns = Math.ceil(Math.sqrt(roles.length));
  const rows = Math.ceil(roles.length / columns);
  for (const [i, r] of roles.entries()) {
    const line = Math.floor(i / columns);
    const count = Math.min(columns, roles.length - line * columns);
    r.x = ((i % columns) - (count - 1) / 2) * 286;
    r.y = (line - (rows - 1) / 2) * 228;
  }
}

function orbit(count) {
  return Math.max(211, count * 27);
}
function position(space, role) {
  if (space.view === "canvas") return { x: role.x, y: role.y };
  const ordered = [...space.roles].sort((a, b) => a.tone - b.tone);
  const angle = -Math.PI / 2 + (2 * Math.PI * ordered.indexOf(role)) / ordered.length;
  const radius = orbit(ordered.length);
  return { x: Math.cos(angle) * radius, y: Math.sin(angle) * radius };
}

function orbitLines(space) {
  const radius = orbit(space.roles.length);
  const lines = vector("g", { class: "ag-orbits" });
  for (const [idx, r] of [100, radius - 42, radius, radius + 68].entries()) {
    const ring = vector("circle", { r, class: "ag-ring ag-ring-" + idx });
    lines.append(ring);
    if (idx === 2) continue;
    const marker = vector("g", { class: "ag-beads ag-beads-" + idx });
    for (const theta of [0.2, 2.3, 4.4]) {
      const cx = r * Math.cos(theta),
        cy = r * Math.sin(theta);
      marker.append(
        vector("circle", { cx, cy, r: 3 }),
        vector("circle", { cx, cy, r: 7, opacity: 0.18 }),
      );
    }
    lines.append(marker);
  }
  for (const role of space.roles) {
    const { x, y } = position(space, role);
    lines.append(vector("path", { d: `M0 0L${x} ${y}`, class: "ag-spoke ag-c" + role.tone }));
  }
  return lines;
}

function connections(space) {
  const paths = vector("g", { class: "ag-links" });
  for (const from of space.roles)
    for (const to of space.roles) {
      if (!from.links.has(to.id)) continue;
      const a = position(space, from),
        b = position(space, to);
      const dx = b.x - a.x,
        dy = b.y - a.y;
      const gap = Math.hypot(dx, dy);
      if (gap < 1) continue;
      const bend = Math.min(gap * 0.19, 92);
      const bendX = (a.x + b.x) / 2 - (dy / gap) * bend,
        bendY = (a.y + b.y) / 2 + (dx / gap) * bend;
      const group = vector("g", { class: "ag-c" + from.tone });
      group.append(vector("path", { d: `M${a.x} ${a.y} Q${bendX} ${bendY} ${b.x} ${b.y}` }));
      const x = (a.x + 2 * bendX + b.x) / 4,
        y = (a.y + 2 * bendY + b.y) / 4;
      group.append(
        vector("path", {
          d: "M-5 -5L1 0L-5 5",
          transform: `translate(${x} ${y}) rotate(${(Math.atan2(dy, dx) * 180) / Math.PI})`,
        }),
      );
      paths.append(group);
    }
  return paths;
}

export function initAgents(ctx) {
  const { root, activity } = ctx;
  let serial = 0,
    downloads = [],
    spaces = [],
    space = null,
    selected = null,
    scene = null,
    monitoring = false,
    drag = null;

  activity.identify((id) => {
    for (const group of spaces) {
      const role = group.roles.find((entry) => entry.id === id);
      if (role) return { name: role.name, group: group.name };
    }
  });

  const promptFor = (role) =>
    ctx.prepare(rolePrompt(role), "chat", ctx.provider(role.target?.provider)?.local === false);
  const draftReady = "Draft ready";
  const status = (role) =>
    role.job
      ? "Working"
      : role.error
        ? "Check task"
        : role.stopped
          ? "Stopped"
          : role.response && role.submitted === promptFor(role)
            ? draftReady
            : role.task.trim()
              ? "Task ready"
              : "Idle";
  function makeRole(name, brief, tone) {
    return {
      id: ++serial,
      name,
      brief,
      tone,
      x: 0,
      y: 0,
      task: "",
      note: "",
      response: "",
      responseModel: "",
      submitted: "",
      target: null,
      effort: "default",
      job: null,
      error: "",
      stopped: false,
      links: new Set(),
    };
  }
  function fresh(workspaceName, seed = true) {
    const roles = seed ? templates.map(([name, brief], i) => makeRole(name, brief, i)) : [];
    if (roles.length) grid(roles);
    return { name: workspaceName, roles, view: "map", map: newCamera(), canvas: newCamera() };
  }
  function chooseWorkspace(next) {
    monitoring = false;
    space = next;
    selected = null;
    paint();
    $("ag-space")?.focus();
  }
  function open() {
    if (!spaces.length) {
      spaces = [fresh("My workspace")];
      space = spaces[0];
    }
    paint();
  }
  function clearSession() {
    monitoring = false;
    downloads = [];
    for (const group of spaces) for (const role of group.roles) if (role.job) cancel(role, true);
    drag = space = selected = scene = null;
    spaces = [];
    root.replaceChildren();
    if (ctx.active() === "agents") open();
  }
  function activeWorkspace(group) {
    return group === space && ctx.active() === "agents";
  }
  function cancel(role, forget = false) {
    const record = role.job?.activity;
    if (role.job?.run) role.job.run.stop(forget);
    else if (role.job) ctx.stop(role.job);
    role.job = null;
    role.stopped = true;
    role.error = "";
    record?.finish("Stopped");
  }

  function workspacePicker() {
    const content = stack();
    for (const item of spaces) {
      const pick = btn(
        "",
        null,
        () => {
          closeModal();
          chooseWorkspace(item);
        },
        "ag-pick" + (item === space ? " current" : ""),
      );
      const working = item.roles.filter((r) => r.job).length;
      pick.append(
        icon("agents", 18),
        box(
          "grow",
          make("strong", "", item.name),
          hint(amount(item.roles.length) + (working ? " · " + working + " working" : "")),
        ),
      );
      if (item === space) pick.append(icon("check", 16));
      if (item === space) pick.setAttribute("aria-current", "true");
      const rename = tool("Rename " + item.name, "edit", () => workspaceEdit(item));
      const remove = tool("Delete " + item.name, "trash", async () => {
        const message =
          "This clears the workspace’s agents, tasks and replies. Running requests will be stopped.";
        if (
          !(await confirmAction(
            "Delete workspace?",
            stack(heading(item.name), para(message)),
            "Delete workspace",
            "danger",
          ))
        )
          return;
        for (const r of item.roles) {
          if (r.job) cancel(r);
          activity.log.forget(r.id);
        }
        spaces = spaces.filter((s) => s !== item);
        if (!spaces.length) spaces.push(fresh("My workspace", false));
        chooseWorkspace(space === item ? spaces[0] : space);
      });
      content.append(row(pick, rename, remove));
    }
    const create = btn("New workspace", "plus", () => workspaceEdit(), "primary");
    create.disabled = spaces.length >= 8;
    content.append(
      hint(
        "Up to eight workspaces per session. Closing Aether or clearing session data removes all agents and drafts.",
      ),
    );
    modal("Workspaces", content, [btn("Done", null, closeModal), create], "ag-dialog");
  }

  function workspaceEdit(item = null) {
    const name = Object.assign(input("Workspace name", item?.name), { required: true, maxLength: 36 });
    const seed = input("", "", "checkbox");
    const save = btn(
      item ? "Save changes" : "Create workspace",
      "check",
      () => {
        name.value = name.value.trim();
        if (!name.reportValidity()) return;
        if (spaces.some((s) => s !== item && s.name.toLowerCase() === name.value.toLowerCase()))
          return toast("Choose a different workspace name.");
        if (item) item.name = name.value;
        else {
          if (spaces.length >= 8) return;
          item = fresh(name.value, seed.checked);
          spaces.push(item);
        }
        closeModal();
        chooseWorkspace(item);
      },
      "primary",
    );
    modal(
      item ? "Rename workspace" : "New workspace",
      stack(
        field("Name", name),
        item ? null : make("label", "ag-option", seed, "Start with five editable roles"),
        hint("Each workspace has its own agents. Nothing is written to disk by this view."),
      ),
      [btn("Back", "left", workspacePicker), save],
      "ag-dialog",
    );
    name.focus();
    name.select();
  }

  function editRole(item = null) {
    if (item?.job) return;
    if (!item && space.roles.length >= limit) return toast("Use up to 12 agents per workspace.");
    const name = Object.assign(input("e.g. Editor", item?.name), { required: true, maxLength: 36 });
    const brief = editArea(item?.brief || "", "Describe how this role should respond.", 1500, 4);
    brief.required = true;
    const palette = box("ag-palette");
    let tone = item?.tone ?? space.roles.length % emblems.length;
    function mark() {
      Array.from(palette.children).forEach((node, i) =>
        node.setAttribute("aria-pressed", String(i === tone)),
      );
    }
    for (const [i, [label, symbol]] of emblems.entries()) {
      const option = tool(label + " · " + symbol, symbol, () => {
        tone = i;
        mark();
      });
      option.className = "ag-swatch ag-c" + i;
      palette.append(option);
    }
    mark();
    const actions = [];
    if (item) {
      actions.push(
        tool("Delete agent", "trash", async () => {
          if (
            !(await confirmAction(
              "Delete agent?",
              stack(heading(item.name), para("This removes its task, draft and connections.")),
              "Delete agent",
              "danger",
            ))
          )
            return;
          activity.log.forget(item.id);
          space.roles = space.roles.filter((r) => r !== item);
          for (const r of space.roles) r.links.delete(item.id);
          selected = null;
          space.map.auto = true;
          paint();
          $("ag-add")?.focus();
        }),
        spacer(),
      );
    }
    const save = btn(
      item ? "Save changes" : "Add agent",
      "check",
      () => {
        name.value = name.value.trim();
        brief.value = brief.value.trim();
        if (!name.reportValidity() || !brief.reportValidity()) return;
        if (space.roles.some((r) => r !== item && r.name.toLowerCase() === name.value.toLowerCase()))
          return toast("Give each agent a unique name in this workspace.");
        if (item) {
          if (item.name !== name.value || item.brief !== brief.value) {
            item.error = "";
            item.stopped = false;
          }
          Object.assign(item, { name: name.value, brief: brief.value, tone });
        } else {
          item = makeRole(name.value, brief.value, tone);
          // Find a free spot without moving the user's arranged cards.
          const positions = Array.from({ length: 25 }, (_, i) => ({
            x: ((i % 5) - 2) * 286,
            y: (Math.floor(i / 5) - 2) * 228,
          }));
          const spot = positions
            .sort((a, b) => Math.hypot(a.x, a.y) - Math.hypot(b.x, b.y))
            .find((pos) =>
              space.roles.every((r) => Math.abs(pos.x - r.x) >= 263 || Math.abs(pos.y - r.y) >= 202),
            );
          space.roles.push(item);
          if (spot) Object.assign(item, spot);
          else grid(space.roles);
          space.canvas.auto = true;
        }
        space.map.auto = true;
        monitoring = false;
        selected = item;
        closeModal();
        paint();
        focusProfile();
      },
      "primary",
    );
    actions.push(btn("Cancel", null, closeModal), save);
    modal(
      item ? "Edit agent" : "Add agent",
      stack(
        field("Agent name", name),
        title("Color & symbol"),
        palette,
        field("Role instructions", brief),
        hint(
          "The name and instructions accompany each task you send from this agent. Agents only return text.",
        ),
      ),
      actions,
      "ag-dialog",
    );
    name.focus();
  }

  function editLinks(item) {
    const targets = space.roles.filter((r) => r !== item);
    const choices = targets.map((r) => {
      const check = input("", "", "checkbox");
      check.checked = item.links.has(r.id);
      return { r, check };
    });
    const body = stack(
      para("Draw outgoing links from " + item.name + ". Links never send text or start another agent."),
      ...choices.map(({ r, check }) => make("label", "ag-option", check, badge(r), r.name)),
    );
    const confirm = btn(
      "Save links",
      "check",
      () => {
        item.links = new Set(choices.filter((x) => x.check.checked).map((x) => x.r.id));
        closeModal();
        paint();
        $("ag-edit-links")?.focus();
      },
      "primary",
    );
    modal("Connections", body, [btn("Cancel", null, closeModal), confirm], "ag-dialog");
  }

  const activeId = () => (ctx.state.running?.status === "tested" ? ctx.state.running.id : "");
  const downloaded = (id) => downloads.find((m) => m.id === id);
  const inventory = async () => (await getMembers(ctx)).filter((m) => m.id);
  function models(p) {
    if (p.id !== "llama") return p.local ? ctx.knownModels(p.id) : p.modes.chat;
    const ids = downloads.filter((m) => m.ready).map((m) => m.id);
    // A tested runtime can still be available while inventory is being refreshed.
    const active = activeId();
    if (active && !ids.includes(active)) ids.unshift(active);
    return ids;
  }
  function usable(target) {
    if (!target) return false;
    const p = ctx.provider(target.provider);
    if (!p?.modes.chat || !models(p).includes(target.localId || target.model)) return false;
    return p.local || (ctx.state.cloud && !ctx.state.locked && ctx.state.keys.includes(p.id));
  }
  function modelPicker(item) {
    const providers = ctx.state.providers.filter((p) => p.modes.chat);
    const prior = item.target || ctx.selected().find((t) => ctx.provider(t.provider)?.local);
    const which = select(
      providers.map((p) => [p.id, p.name + (p.local ? " · Local" : " · Cloud")]),
      prior?.provider || "llama",
    );
    which.id = "ag-provider";
    const model = select([]);
    model.id = "ag-model";
    const config = stack();
    let revision = 0;
    let effort, pendingInventory;
    function target() {
      const provider = which.value;
      return {
        provider,
        model: provider === "llama" ? "aether-local" : model.value,
        localId: provider === "llama" ? model.value : null,
      };
    }
    function label(choice) {
      return downloaded(choice.localId)?.name || ctx.labelModel(choice);
    }
    const save = btn(
      "Use model",
      "check",
      () => {
        if (!usable(target()) || item.job) return toast("Choose an available chat model.");
        const choice = target();
        const level = effort?.value() || "default";
        if (
          item.target?.provider !== choice.provider ||
          item.target?.model !== choice.model ||
          item.target?.localId !== choice.localId ||
          item.effort !== level
        ) {
          item.submitted = "";
          item.error = "";
          item.stopped = false;
        }
        item.target = { ...choice, label: label(choice) };
        item.effort = level;
        closeModal();
        paint();
        $("ag-task")?.focus();
      },
      "primary",
    );
    async function populate() {
      const p = ctx.provider(which.value);
      const mine = ++revision;
      const managed = p.id === "llama";
      if (managed) {
        save.disabled = true;
        config.replaceChildren(hint("Checking downloaded models…"));
        pendingInventory ??= inventory();
        try {
          const items = await pendingInventory;
          if (mine !== revision || !config.isConnected) return;
          downloads = items;
        } catch {
          if (mine !== revision || !config.isConnected) return;
          downloads = [];
          toast("Could not check downloads. Open Model library to review your files.");
        }
      }
      const choices = models(p);
      const preferred = managed
        ? prior?.localId || activeId()
        : prior?.provider === p.id
          ? prior.model
          : undefined;
      config.replaceChildren();
      const rows = choices.map((id) => {
        if (!managed) return [id, ctx.labelModel({ provider: p.id, model: id })];
        const name = label({ provider: p.id, model: "aether-local", localId: id });
        return [id, name + (id === activeId() ? " · Active" : "")];
      });
      // A deleted assignment must never silently select another file.
      if (managed && preferred && !choices.includes(preferred)) {
        rows.unshift(["", "Choose another downloaded model"]);
      }
      options(model, rows, preferred);
      save.disabled = !usable(target());
      if (!p.local && (!ctx.state.cloud || !ctx.state.keys.includes(p.id))) {
        config.append(
          notice(
            ctx.state.locked
              ? "External access is locked for this session."
              : "Enable cloud APIs and add a session key for " + p.name + " first.",
            "lock",
          ),
        );
        if (!ctx.state.locked) config.append(btn("Privacy & keys", "shield", () => ctx.go("privacy")));
        return;
      }
      if (managed && !choices.length) {
        config.append(
          hint(
            downloads.length
              ? "Install llama-server or use a desktop build with local engines."
              : "Download a GGUF chat model in the library first.",
          ),
          btn("Model library", "cube", () => ctx.go("library")),
        );
        return;
      }
      if (choices.length) {
        if (effort) effort.set(p.id, model.value);
        else
          effort = makeEffort(ctx, {
            provider: p.id,
            model: model.value,
            initial: item.effort,
          });
        config.append(field("Chat model", model), effort.root);
      }
      if (!p.local)
        config.append(btn("Manage models in Privacy & keys", "key", () => ctx.go("privacy"), "subtle"));
      if (p.local && p.id !== "llama") {
        config.append(
          commitButton(
            choices.length ? "Refresh models" : "Scan local models",
            "refresh",
            async () => {
              const list = await ctx.scan(p.id);
              if (!config.isConnected || which.value !== p.id || revision !== mine) return;
              const restore =
                document.activeElement === document.body || config.contains(document.activeElement);
              populate();
              if (restore) (list.length ? model : which).focus();
              if (!list.length) toast("Load a chat model in " + p.name + " and scan again.");
            },
            "secondary",
          ),
        );
      }
      if (managed) {
        config.append(
          modelInfo,
          btn("Model library", "cube", () => ctx.go("library"), "subtle"),
        );
        describeDownload();
      } else
        config.append(
          hint(
            p.local
              ? "This agent uses the selected local engine."
              : "You’ll review and confirm each prompt sent to " + p.name + ". Charges can apply.",
          ),
        );
    }
    const modelInfo = box("ag-model-info");
    function describeDownload() {
      if (!model.value) {
        modelInfo.replaceChildren(
          hint(
            "The assigned model is unavailable. Restore it in Model library or choose a replacement.",
          ),
        );
        return;
      }
      const entry = downloaded(model.value);
      modelInfo.replaceChildren(
        hint(entry?.detail || "Active GGUF"),
        hint(
          model.value === activeId()
            ? "This agent will use your running model."
            : "When you generate, review memory use and confirm a temporary local run. Your active model may need to stop.",
        ),
      );
    }
    which.onchange = populate;
    model.onchange = () => {
      effort?.set(which.value, model.value);
      if (which.value === "llama") describeDownload();
      save.disabled = !usable(target());
    };
    populate();
    modal(
      "Choose a model",
      stack(field("Provider", which), config),
      [btn("Cancel", null, closeModal), save],
      "ag-dialog",
    );
  }

  function passage(area) {
    return area.selectionStart === area.selectionEnd
      ? area.value
      : area.value.slice(area.selectionStart, area.selectionEnd);
  }

  function projectButton(area, kind) {
    const save = btn(
      "Save to project",
      "folder",
      () => {
        const text = passage(area);
        if (!text.trim()) {
          area.focus();
          return toast("Choose a passage with text.");
        }
        if (new TextEncoder().encode(text).length > 32768) {
          area.focus();
          return toast("Select a shorter passage. A project note holds up to 32 KiB of UTF-8 text.");
        }
        // Pass only the visible text. Keep the prompt, identity and private
        // Activity notes in the agent workspace.
        ctx.saveProjectNote(text, kind, area.selectionStart !== area.selectionEnd);
      },
      "subtle",
    );
    save.id = "ag-project-" + kind;
    save.title = "Save the selected text or this " + kind + " as a project note";
    save.setAttribute("aria-label", "Save to project · " + kind);
    save.setAttribute("aria-haspopup", "dialog");
    return save;
  }

  function handoff(item, area) {
    const available = space.roles.filter((r) => r !== item && !r.job);
    if (!available.length) return toast("Add another agent or wait for one to finish.");
    const destination = select(
      available.map((r) => [String(r.id), r.name]),
      String(available.find((r) => item.links.has(r.id))?.id || available[0].id),
    );
    const selectedText = area.selectionStart !== area.selectionEnd;
    const draft = editArea(passage(area), "Text for the receiving agent", taskLimit, 7);
    draft.id = "ag-handoff-text";
    const info = hint();
    const receiver = () => available.find((r) => String(r.id) === destination.value);
    const updated = () => [receiver().task.trim(), draft.value.trim()].filter(Boolean).join("\n\n");
    const apply = btn(
      "Add to prompt",
      "arrow",
      () => {
        const next = receiver(),
          content = updated();
        if (!draft.value.trim() || content.length > taskLimit || next.job) return;
        next.task = content;
        next.error = "";
        next.stopped = false;
        item.links.add(next.id);
        selected = next;
        closeModal();
        paint();
        const task = $("ag-task");
        task.focus();
        task.setSelectionRange(task.value.length, task.value.length);
      },
      "primary",
    );
    function update() {
      const total = updated().length;
      const tooLong = total > taskLimit;
      info.textContent = tooLong
        ? "Shorten the text to fit a 30,000-character task."
        : `${total.toLocaleString()} characters after appending. Review the prompt in ${receiver().name} before sending.`;
      apply.disabled = tooLong || !draft.value.trim();
    }
    destination.onchange = draft.oninput = update;
    update();
    modal(
      "Hand off a draft",
      stack(
        field("To agent", destination),
        field(selectedText ? "Selected text" : "Draft text", draft),
        info,
        notice("This only adds text to another task. Nothing is sent to a model.", "lock"),
      ),
      [btn("Cancel", null, closeModal), apply],
      "wide ag-dialog",
    );
  }

  async function temporaryRun(item, target, ctrl, text, valid) {
    const member = downloaded(target.localId);
    if (!member?.ready) throw Error("Choose an installed GGUF chat model first.");
    // The shared approval flow adds the current instructions and checks the
    // selected file's memory needs. Do not prepend instructions a second time.
    ctrl.activity.stage("Awaiting approval");
    const request = await approveMembers(ctx, [member], rolePrompt(item), "auto", valid);
    if (!request || !valid()) return null;
    if (request.prompts.get(member.key) !== text)
      throw Error("The prompt changed. Review the task and generate again.");
    ctrl.activity.stage("Working");
    ctrl.run = createRun(ctx);
    let answer;
    await ctrl.run.execute(
      request,
      (_, result) => {
        answer = result;
      },
      (_, message) => {
        ctrl.message = message;
        if (valid() && $("ag-progress")) $("ag-progress").textContent = message;
      },
    );
    if (answer?.error) throw Error(answer.error);
    return answer;
  }

  async function generate(item) {
    if (item.job || !item.task.trim()) return;
    if (!usable(item.target)) return modelPicker(item);
    const group = space,
      target = { ...item.target, effort: item.effort, prepared: true },
      text = promptFor(item),
      ctrl = {};
    const p = ctx.provider(target.provider);
    item.job = ctrl;
    ctrl.activity = activity.log.start({
      roleId: item.id,
      title: "Agent draft",
      area: "Agents",
      route: p.local ? "Local" : "Cloud",
      state: p.local ? "Starting" : "Awaiting approval",
    });
    let outcome = "Cancelled",
      unused = [];
    item.stopped = false;
    item.error = "";
    const current = () =>
      item.job === ctrl && !ctrl.stop && spaces.includes(group) && group.roles.includes(item);
    const ready = () => current() && activeWorkspace(group) && selected === item;
    try {
      // Disable edits before asking. Once the exact request has been approved,
      // changing views does not revoke it. Stop and workspace removal still do.
      if (!p.local) {
        ctrl.message = "Waiting for cloud approval…";
        updateDraft(item);
      }
      const shared = p.local ? [] : await ctx.authorize([target], text, "chat", "agents");
      if (!shared) return;
      unused = shared;
      if (target.localId) {
        ctrl.activity.stage("Checking model");
        ctrl.message = "Checking local model…";
        if (ready()) updateDraft(item);
        const items = await inventory();
        if (!current()) return;
        downloads = items;
      }
      if (!current()) return;
      if (!usable(target)) throw Error("Model access changed. Choose a model again.");
      let answer;
      if (target.localId && target.localId !== activeId()) {
        // A temporary worker still needs a visible memory approval.
        if (!ready()) return;
        answer = await temporaryRun(item, target, ctrl, text, ready);
        if (!answer) return;
      } else {
        ctrl.activity.stage("Working");
        ctrl.message = "Writing a draft…";
        if (ready()) updateDraft(item);
        unused = [];
        answer = await ctx.job(
          "generate",
          {
            mode: "chat",
            provider: target.provider,
            model: target.model,
            label: target.label,
            prompt: text,
            ...shared[0],
            prepared: true,
            options: { effort: target.effort },
            confirm: target.provider,
          },
          ctrl,
          (progress) => {
            if (!current() || !progress.chunk) return;
            const prior = ctrl.partial || "";
            const chunk = String(progress.chunk).slice(0, 64000 - prior.length);
            if (!chunk) return;
            ctrl.partial = prior + chunk;
            const output = ready() && $("ag-partial");
            if (output) {
              const follow = output.scrollHeight - output.clientHeight - output.scrollTop <= 1;
              output.append(chunk);
              if (follow) output.scrollTop = output.scrollHeight;
            }
          },
        );
      }
      if (!current()) return;
      if (typeof answer.text !== "string" || !answer.text.trim())
        throw Error("The model returned no draft.");
      item.response = answer.text.slice(0, 64000);
      item.shortened = answer.text.length > 64000;
      item.truncated = answer.truncated === true;
      item.responseProvider = target.provider;
      // Preserve the reviewed edit as the sent copy, without replacing the
      // original task that determines when this response is out of date.
      item.submitted = text;
      item.edited = !!shared[0] && shared[0].prompt !== text;
      outcome = "Completed";
      item.responseModel = p.name + " · " + target.label + effortLabel(target.effort);
    } catch (error) {
      outcome = "Failed";
      if (current()) item.error = error.message || "The draft could not be generated.";
    } finally {
      if (unused.length) await releaseApprovals(ctx, unused);
      if (current()) {
        item.job = null;
        ctrl.activity.finish(outcome);
        if (activeWorkspace(group)) updateDraft(item);
      }
    }
  }

  // A job can finish after navigation or while a prompt is being read.
  // Keep the stage and inspector controls mounted throughout the run.
  function updateDraft(item) {
    updateNode(item);
    if (selected === item) scene?.refreshInspector();
  }

  function inspector(item) {
    const pane = make("aside", "ag-inspector ag-glass ag-c" + item.tone);
    pane.setAttribute("aria-label", item.name + " profile");
    const edit = tool("Edit agent", "edit", () => editRole(item));
    const links = tool("Edit connections", "agents", () => editLinks(item));
    links.id = "ag-edit-links";
    links.disabled = space.roles.length < 2;
    const close = tool("Close profile", "close", closeInspector);
    const state = hint(status(item));
    state.setAttribute("role", "status");
    const header = box(
      "ag-topline",
      badge(item),
      box("grow", heading(item.name), state),
      links,
      edit,
      close,
    );
    const provider = item.target && ctx.provider(item.target.provider);
    const modelInfo = hint("");
    let allowed;
    const choose = btn("", null, () => modelPicker(item), "ag-model-button");
    choose.id = "ag-choose";
    choose.setAttribute("aria-haspopup", "dialog");
    choose.append(
      icon(provider && !provider.local ? "cloud" : "cube", 17),
      box("grow", make("strong", "truncate", item.target?.label || "Choose model"), modelInfo),
      icon("down", 15),
    );
    const task = editArea(item.task, "Describe the task for " + item.name + "…", taskLimit, 4);
    task.id = "ag-task";
    const exact = make("pre", "", promptFor(item));
    const prompt = make("details", "ag-prompt", make("summary", "", "Review exact prompt"), exact);
    const brief = para(item.brief);
    brief.className = "ag-brief";
    const over = hint("");
    over.classList.add("warn");
    const noteButton = btn("Obsidian note", "crystal", () => ctx.addNote(task), "subtle");
    noteButton.id = "ag-context-note";
    const saveTask = projectButton(task, "task");
    const result = stack();
    const content = box(
      "ag-content stack",
      brief,
      choose,
      field("Task", task),
      over,
      box("row wrap", noteButton, saveTask),
      prompt,
      result,
    );
    const submit = btn("", null, () => {
      if (item.job) {
        cancel(item);
        updateDraft(item);
      } else generate(item);
    });
    submit.id = "ag-generate";
    submit.onkeydown = (event) => {
      // Holding Enter must not also stop or restart the same draft.
      if (event.key === "Enter" && event.repeat) event.preventDefault();
    };
    const draftTitle = title("");
    draftTitle.id = "ag-draft-title";
    function validate() {
      const id = item.target?.localId;
      const max = promptLimit(
        { ...item.target, promptLimit: downloaded(id)?.promptLimit },
        id === activeId() ? ctx.state.running : null,
      );
      over.hidden = exact.textContent.length <= max;
      over.textContent =
        "Shorten the task or custom instructions to fit " + max.toLocaleString() + " characters.";
      saveTask.disabled = !!item.job || !item.task.trim();
      submit.disabled = !item.job && (!item.task.trim() || !allowed || !over.hidden);
      const phase = status(item);
      if (state.textContent !== phase) state.textContent = phase;
      draftTitle.textContent = phase === draftReady ? "Last draft" : "Earlier draft";
    }
    task.oninput = () => {
      item.task = task.value;
      if (item.error) {
        result.querySelector(".ag-error")?.remove();
        result.hidden = !item.response;
      }
      item.error = "";
      item.stopped = false;
      exact.textContent = promptFor(item);
      validate();
      updateNode(item);
    };
    const clear = tool("Clear task and draft", "trash", async () => {
      if (
        !(await confirmAction(
          "Clear this agent’s text?",
          para(
            "This removes the task, reply, private note and activity records. Saved project notes and text handed to other agents stay in place.",
          ),
          "Clear text",
          "danger",
        ))
      )
        return;
      activity.log.forget(item.id);
      Object.assign(item, {
        task: "",
        note: "",
        edited: false,
        response: "",
        submitted: "",
        responseModel: "",
        stopped: false,
        error: "",
      });
      paint();
      $("ag-task")?.focus();
    });
    const read = tool("Read draft", "file", () => result.querySelector("#ag-reply")?.focus());
    read.id = "ag-read";
    const policy = hint("");
    function refresh() {
      const busy = !!item.job;
      const submitting = document.activeElement === submit;
      const reading = result.contains(document.activeElement);
      edit.disabled = choose.disabled = noteButton.disabled = clear.disabled = busy;
      task.readOnly = busy;
      read.hidden = busy || !item.response;
      allowed = usable(item.target);
      modelInfo.textContent = provider
        ? provider.name +
          " · " +
          (allowed ? (provider.local ? "Local" : "Cloud") : "Unavailable") +
          effortLabel(item.effort)
        : "Local or cloud API";
      policy.textContent = !allowed
        ? "Choose an available model to run this task."
        : item.target?.localId && item.target.localId !== activeId()
          ? "You’ll confirm memory use before this temporary local run."
          : provider.local
            ? "Only this prompt goes to your local engine."
            : "You’ll confirm the prompt before it leaves this device.";
      submit.className = busy ? "danger" : "primary";
      submit.replaceChildren(
        icon(busy ? "stop" : "sparkle", 16),
        busy ? "Stop" : item.response ? "Generate again" : "Generate draft",
      );
      validate();
      result.hidden = !busy && !item.response && !item.error;
      result.replaceChildren();
      appendResult(item, result, draftTitle);
      if (reading) (result.querySelector("#ag-reply, #ag-partial") || task).focus();
      else if (submitting && submit.disabled) choose.focus();
    }
    refresh();
    pane.append(header, content, box("ag-run", policy, row(clear, read, submit)));
    return { pane, refresh };
  }

  function appendResult(item, content, draftTitle) {
    if (item.job) {
      const partial = make("pre", "ag-partial", item.job.partial || "");
      partial.id = "ag-partial";
      partial.tabIndex = 0;
      partial.setAttribute("aria-label", "Draft in progress");
      const progress = box("waiting", item.job.message || "Writing a draft…");
      progress.id = "ag-progress";
      content.append(progress, partial);
    }
    if (item.error) content.append(box("ag-error bad", item.error));
    if (item.response && !item.job) {
      const answer = editArea(item.response, "", 64000, 7);
      answer.readOnly = true;
      answer.id = "ag-reply";
      answer.setAttribute("aria-labelledby", draftTitle.id + " ag-draft-source");
      const source = hint(item.responseModel + (item.edited ? " · Used edited cloud text" : ""));
      source.id = "ag-draft-source";
      const copy = tool("Copy draft", "copy", () => ctx.copy(passage(answer)));
      const pass = btn("Hand off", "arrow", () => handoff(item, answer), "secondary");
      pass.id = "ag-handoff";
      const chat = btn("Use in chat", "bubble", () => ctx.useDraft(passage(answer)));
      const email = btn("Email draft", "mail", () =>
        ctx.toEmailDraft(
          passage(answer),
          item.name + " · Agents",
          // A passage picked before the end is complete in itself.
          item.truncated && item.response.endsWith(passage(answer)),
        ),
      );
      const note = btn("Save to Obsidian", "book", () =>
        ctx.saveNote(passage(answer), item.name + " draft"),
      );
      chat.id = "ag-chat-draft";
      email.id = "ag-email-draft";
      note.id = "ag-note";
      content.append(
        make("hr"),
        row(draftTitle, spacer(), projectButton(answer, "draft"), copy),
        source,
        answer,
        item.truncated ? cutOffNotice(item.responseProvider) : null,
        hint(
          item.shortened
            ? "Showing the first 64,000 characters. Select a shorter passage to save or share."
            : "Select a passage to use just that text. Chat and email open as unsent drafts.",
        ),
        box("row wrap", pass, chat, email, note),
      );
    }
  }

  function closeInspector() {
    const prior = selected;
    selected = null;
    paint();
    if (prior) scene.nodes.get(prior)?.focus({ preventScroll: true });
  }

  function focusProfile() {
    const choose = $("ag-choose");
    (choose?.disabled ? $("ag-task") : choose)?.focus();
  }

  function place(node, point) {
    node.style.setProperty("--ag-x", point.x + "px");
    node.style.setProperty("--ag-y", point.y + "px");
  }

  function agentNode(item) {
    const map = space.view === "map";
    const button = btn(
      "",
      null,
      () => {
        selected = item;
        paint();
        focusProfile();
      },
      (map ? "ag-orb" : "ag-card") + " ag-c" + item.tone,
    );
    const state = make("span", "ag-status");
    button.dataset.agent = String(item.id);
    button.setAttribute("aria-pressed", String(selected === item));
    button.title = item.name + " · " + item.brief;
    const name = make("strong", "truncate", item.name);
    if (map) {
      button.append(badge(item), box("ag-orb-label", name, state));
    } else {
      button.append(
        box("ag-card-header", badge(item), box("grow", name, state), icon("menu", 15)),
        box("ag-card-text"),
        box(
          "ag-card-base",
          icon(item.target && !ctx.provider(item.target.provider)?.local ? "cloud" : "cube", 15),
          make("span", "truncate", item.target?.label || "Choose model"),
          spacer(),
          item.links.size ? icon("agents", 15) : null,
          item.links.size ? String(item.links.size) : null,
        ),
      );
    }
    setNodeStatus(button, item);
    place(button, position(space, item));
    return button;
  }
  function setNodeStatus(node, item) {
    const phase = status(item);
    node.setAttribute("aria-label", item.name + " · " + phase);
    node.classList.toggle("working", !!item.job);
    node.querySelector(".ag-status").textContent = phase;
    const preview = node.querySelector(".ag-card-text");
    if (preview)
      preview.textContent = phase === draftReady ? item.response : item.task.trim() || item.brief;
  }
  function updateNode(item) {
    const node = scene?.nodes.get(item);
    if (!node) return;
    setNodeStatus(node, item);
    if (scene.meta) scene.meta.textContent = summary();
  }
  function summary() {
    const running = space.roles.filter((r) => r.job).length;
    return running ? running + " working" : amount(space.roles.length);
  }
  function help() {
    modal(
      "Working with agents",
      stack(
        heading("One task at a time"),
        para(
          "Open an agent, choose a model and write a task. Review the exact prompt to see what the model will receive. Your earlier replies and chat history stay separate.",
        ),
        heading("Connect and hand off"),
        para(
          "Links describe your workflow. Use Hand off to add a draft or selected passage to another agent’s task. Only Generate sends a request.",
        ),
        heading("Navigate the canvas"),
        para(
          "Drag cards to arrange them. Drag the background to pan or scroll to zoom. When a card has keyboard focus, use the arrow keys to move it. Press 0 to fit everything or Escape to close a profile.",
        ),
        notice(
          "Agent workspaces live in memory until you clear this session or close Aether. An external provider may retain prompts you send to it.",
          "lock",
        ),
      ),
      [btn("Done", "check", closeModal, "primary")],
      "wide ag-dialog",
    );
  }
  function chooseView(view) {
    monitoring = view === "activity";
    if (monitoring) selected = null;
    else space.view = view;
    paint();
    $("ag-" + view)?.focus({ preventScroll: true });
  }
  function topBar() {
    const workspace = btn("", null, workspacePicker, "ag-space ag-glass");
    workspace.id = "ag-space";
    workspace.setAttribute("aria-haspopup", "dialog");
    workspace.title = "Manage workspaces";
    workspace.append(icon("stack", 18), make("span", "truncate", space.name), icon("down", 15));
    const views = box("ag-modes ag-glass");
    views.setAttribute("role", "group");
    views.setAttribute("aria-label", "Workspace views");
    for (const [name, label, glyph] of [
      ["map", "Map", "agents"],
      ["canvas", "Canvas", "shapes"],
      ["activity", "Activity", "clock"],
    ]) {
      const button = btn(label, glyph, () => chooseView(name), "ag-mode");
      button.id = "ag-" + name;
      button.setAttribute(
        "aria-pressed",
        String(monitoring ? name === "activity" : space.view === name),
      );
      button.title = label;
      views.append(button);
    }
    const add = btn("Add agent", "plus", () => editRole(), "primary");
    add.id = "ag-add";
    add.setAttribute("aria-label", "Add agent");
    add.title = "Add agent";
    return box("ag-toolbar", workspace, views, add);
  }

  function footer() {
    const label = btn("100%", null, () => zoom(1), "ag-percent");
    label.title = "Reset zoom to 100%";
    label.id = "ag-percent";
    scene.zoomLabel = label;
    const fit = tool("Fit workspace", "focus", () => {
      camera().auto = true;
      transform();
    });
    fit.id = "ag-fit";
    const minus = tool("Zoom out", "minus", () => zoom(camera().zoom / 1.2));
    minus.id = "ag-minus";
    const plus = tool("Zoom in", "plus", () => zoom(camera().zoom * 1.2));
    plus.id = "ag-plus";
    const tools = box("ag-controls ag-glass", minus, label, plus, box("ag-rule"), fit);
    if (space.view === "canvas") {
      const tidy = tool("Arrange cards", "refresh", () => {
        grid(space.roles);
        space.canvas.auto = true;
        paint();
        $("ag-arrange")?.focus();
      });
      tidy.id = "ag-arrange";
      tools.append(tidy);
    }
    const guide = btn("Session only", "lock", help, "ag-session ag-glass");
    guide.title = "How agents and privacy work";
    guide.append(icon("help", 14));
    return box("ag-footer", guide, tools);
  }

  function camera() {
    return space[space.view];
  }
  function frame() {
    const width = scene.stage.clientWidth;
    const height = scene.stage.clientHeight;
    return {
      x: width / 2,
      y: height / 2 + 5,
      width: Math.max(170, width - 42),
      height: Math.max(132, height - 152),
    };
  }
  // The narrow layout draws the profile over the map. Don't let Tab land on
  // covered controls. Keep any exposed cards available for switching roles.
  function profileOverlap() {
    if (!scene?.pane) return;
    const { stage, pane } = scene;
    const overlaid = pane.offsetLeft < stage.clientWidth;
    if (!overlaid && !scene.overlaid) return;
    scene.overlaid = overlaid;
    stage.tabIndex = overlaid ? -1 : 0;
    const edge = pane.getBoundingClientRect().left;
    const buttons = [...stage.querySelectorAll("button"), ...scene.footer.querySelectorAll("button")];
    const covered = buttons.filter((button) => {
      if (!overlaid) return false;
      const rect = button.getBoundingClientRect();
      return rect.left + rect.width / 2 > edge;
    });
    // Move focus first when resizing, before the old control becomes inert.
    if (overlaid && (stage === document.activeElement || covered.includes(document.activeElement)))
      focusProfile();
    for (const button of buttons) {
      const hidden = covered.includes(button);
      if (button.inert !== hidden) button.inert = hidden;
    }
  }

  // Zooming and panning can leave a card outside the viewport. A keyboard
  // user should be able to Tab back to it without having to reset the map.
  function revealFocusedRole() {
    const node = document.activeElement;
    if (!scene?.plane.contains(node) || !node.matches("button:focus-visible")) return;
    const bounds = scene.stage.getBoundingClientRect();
    const rect = node.getBoundingClientRect();
    const width = scene.overlaid ? scene.pane.offsetLeft : bounds.width;
    const area = frame();
    const dx = bounds.left + width / 2 - (rect.left + rect.width / 2);
    const dy = bounds.top + area.y - (rect.top + rect.height / 2);
    if (
      Math.abs(dx) <= Math.max(1, (width - rect.width) / 2 - 8) &&
      Math.abs(dy) <= Math.max(1, (area.height - rect.height) / 2)
    )
      return;
    const cam = camera();
    cam.auto = false;
    cam.x += dx;
    cam.y += dy;
    transform();
  }

  function transform() {
    if (!scene || !scene.stage.clientWidth) return;
    const cam = camera(),
      area = frame();
    if (cam.auto) {
      const map = space.view === "map";
      const points = space.roles.map((item) => position(space, item));
      const xs = points.map((p) => p.x),
        ys = points.map((p) => p.y);
      if (map || !points.length) {
        xs.push(0);
        ys.push(0);
      }
      const minX = Math.min(...xs),
        maxX = Math.max(...xs),
        minY = Math.min(...ys),
        maxY = Math.max(...ys);
      const w = maxX - minX + (map ? 166 : 260),
        h = maxY - minY + (map ? 136 : 200);
      cam.zoom = Math.min(map ? 1.22 : 1.12, area.width / w, area.height / h);
      cam.x = (-(minX + maxX) / 2) * cam.zoom;
      cam.y = (-(minY + maxY) / 2) * cam.zoom;
    }
    scene.plane.style.transform = `translate(${area.x + cam.x}px,${area.y + cam.y}px) scale(${cam.zoom})`;
    const dots = clamp(26 * cam.zoom, 10, 52);
    scene.stage.style.setProperty("--ag-grid", dots + "px");
    scene.stage.style.setProperty("--ag-offset", `${cam.x % dots}px ${cam.y % dots}px`);
    scene.zoomLabel.textContent = Math.round(cam.zoom * 100) + "%";
    profileOverlap();
  }
  function zoom(level, x = 0, y = 0) {
    const cam = camera();
    const next = clamp(level, Math.min(0.2, cam.zoom), 2.8);
    const factor = next / cam.zoom;
    cam.x = x - (x - cam.x) * factor;
    cam.y = y - (y - cam.y) * factor;
    cam.auto = false;
    cam.zoom = next;
    transform();
  }
  function move(item, x, y) {
    item.x = clamp(x, -worldLimit, worldLimit);
    item.y = clamp(y, -worldLimit, worldLimit);
    place(scene.nodes.get(item), item);
    const lines = connections(space);
    scene.links.replaceWith(lines);
    scene.links = lines;
    profileOverlap();
  }
  function controls(stage) {
    let suppress = false;
    stage.addEventListener("focusin", revealFocusedRole);
    stage.onwheel = (e) => {
      e.preventDefault();
      const bounds = stage.getBoundingClientRect(),
        area = frame();
      const delta = e.deltaY * (e.deltaMode === 1 ? 18 : e.deltaMode === 2 ? 180 : 1);
      zoom(
        camera().zoom * Math.exp(-clamp(delta, -240, 240) * 0.0018),
        e.clientX - bounds.left - area.x,
        e.clientY - bounds.top - area.y,
      );
    };
    stage.onpointerdown = (e) => {
      if (e.button !== 0 || !e.isPrimary) return;
      suppress = false;
      const card = e.target.closest(".ag-card");
      if (!card && e.target.closest("button")) return;
      const item = card ? space.roles.find((r) => String(r.id) === card.dataset.agent) : null;
      const start = item || camera();
      drag = { id: e.pointerId, item, x: start.x, y: start.y, left: e.clientX, top: e.clientY };
      const target = card || stage;
      if (!card) stage.focus({ preventScroll: true });
      if (target.hasPointerCapture(e.pointerId) === false) {
        try {
          target.setPointerCapture(e.pointerId);
        } catch {
          drag = null;
        }
      }
    };
    function updateDrag(e) {
      if (!drag || e.pointerId !== drag.id) return;
      const dx = e.clientX - drag.left,
        dy = e.clientY - drag.top;
      if (!suppress && Math.hypot(dx, dy) < 4) return;
      suppress = true;
      stage.classList.add("moving");
      const cam = camera();
      cam.auto = false;
      if (drag.item) move(drag.item, drag.x + dx / cam.zoom, drag.y + dy / cam.zoom);
      else {
        cam.x = drag.x + dx;
        cam.y = drag.y + dy;
        transform();
      }
    }
    function finishDrag(e) {
      if (e.pointerId !== drag?.id) return;
      // A fast release can arrive before the next pointermove frame.
      // Cancellation and lost capture must not reposition the card.
      if (e.type === "pointerup") updateDrag(e);
      drag = null;
      stage.classList.remove("moving");
    }
    stage.onpointermove = updateDrag;
    stage.onpointerup = stage.onpointercancel = stage.onlostpointercapture = finishDrag;
    stage.addEventListener(
      "click",
      (e) => {
        if (suppress && e.detail) {
          e.preventDefault();
          e.stopPropagation();
          suppress = false;
        } else if (!e.target.closest("button") && selected) closeInspector();
      },
      true,
    );
    stage.onkeydown = (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const cam = camera();
      const direction = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[
        e.key
      ];
      if (direction) {
        const item =
          space.view === "canvas"
            ? space.roles.find((r) => String(r.id) === e.target.dataset.agent)
            : null;
        const [dx, dy] = direction.map((n) => n * (e.shiftKey ? 48 : 12));
        cam.auto = false;
        if (item) move(item, item.x + dx, item.y + dy);
        else {
          cam.x -= dx;
          cam.y -= dy;
          transform();
        }
      } else if (e.key === "+" || e.key === "=") zoom(cam.zoom * 1.2);
      else if (e.key === "-") zoom(cam.zoom / 1.2);
      else if (e.key === "0") {
        cam.auto = true;
        transform();
      } else return;
      if (e.target !== stage && (!direction || space.view === "canvas")) revealFocusedRole();
      e.preventDefault();
    };
  }

  function paint() {
    drag = null;
    activity.detach();
    if (monitoring) {
      scene = null;
      root.classList.remove("ag-inspecting");
      root.dataset.view = "activity";
      const { body, paint: refresh } = agentTasks({
        activity,
        spaces,
        status,
        badge,
        cancel,
        provider: ctx.provider,
        open(group, role) {
          space = group;
          selected = role;
          monitoring = false;
          paint();
          $("ag-task")?.focus();
        },
      });
      root.replaceChildren(topBar(), body);
      activity.attach(body, refresh);
      return;
    }
    const stage = box("ag-stage"),
      plane = box("ag-plane");
    stage.tabIndex = 0;
    stage.setAttribute("role", "group");
    stage.setAttribute("aria-label", space.name + ". Drag to pan, scroll to zoom, press 0 to fit.");
    stage.append(plane);
    scene = { stage, plane, nodes: new Map() };
    root.classList.toggle("ag-inspecting", !!selected);
    root.dataset.view = space.view;
    if (space.roles.length) {
      const svg = vector("svg", { "aria-hidden": "true", width: 1, height: 1, class: "ag-graph" });
      if (space.view === "map") {
        svg.append(orbitLines(space));
        const center = btn("", null, workspacePicker, "ag-center");
        scene.meta = hint(summary());
        center.append(icon("agents", 24), make("strong", "", space.name), scene.meta);
        center.title = "Manage workspaces";
        plane.append(center);
      }
      scene.links = connections(space);
      svg.append(scene.links);
      plane.prepend(svg);
      for (const item of space.roles) {
        const node = agentNode(item);
        scene.nodes.set(item, node);
        plane.append(node);
      }
      controls(stage);
    } else {
      stage.append(
        box(
          "ag-empty ag-glass",
          icon("agents", 38),
          heading(space.name),
          para("Add an agent and choose a role to start a draft."),
          btn("Add your first agent", "plus", () => editRole(), "primary"),
        ),
      );
    }
    scene.footer = footer();
    root.replaceChildren(stage, topBar(), scene.footer);
    if (selected) {
      const { pane, refresh } = inspector(selected);
      scene.pane = pane;
      scene.refreshInspector = refresh;
      root.append(pane);
    }
    transform();
  }
  root.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && selected && !e.isComposing) {
      e.preventDefault();
      closeInspector();
    }
  });
  new ResizeObserver(() => {
    transform();
    revealFocusedRole();
  }).observe(root);
  return { open, clearSession };
}
