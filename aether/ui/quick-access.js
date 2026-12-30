import { $, box, btn, hint, input, make, problem, spacer, tool } from "./kit.js";
import { icon } from "./icons.js";
import { initQuickLayout } from "./quick-layout.js";
import { displayRows, findChats, findCommands, moveSelection } from "./quick-search.js";

const glyph = {
  Actions: "search",
  Chats: "chat",
  Obsidian: "crystal",
  Inbox: "mail",
  Calendar: "calendar",
};

export function initQuickAccess(ctx) {
  const layout = initQuickLayout(ctx);
  const shortcut = layout.modifier + "+K";
  const launch = $("quick-open");
  launch.title = "Search and commands (" + shortcut + ")";
  launch.setAttribute("aria-keyshortcuts", "Control+k Meta+k");
  launch.querySelector("kbd").textContent = shortcut;
  const panel = make("dialog");
  panel.id = "quick-palette";
  panel.setAttribute("aria-label", "Search and commands");
  document.body.append(panel);
  const providers = new Map();
  let version = 0,
    timer,
    field,
    list,
    status,
    selected = -1,
    results = [];
  const scopes = new Set();

  function dismissPalette() {
    version++;
    clearTimeout(timer);
    scopes.clear();
    selected = -1;
    results = [];
    if (field) field.value = "";
    if (panel.open) panel.close();
    panel.replaceChildren();
    field = list = status = null;
  }

  function register(name, search) {
    if (!name || typeof search !== "function") throw Error("Choose a local search provider.");
    providers.set(name, search);
    return () => {
      if (providers.get(name) === search) {
        providers.delete(name);
        if (panel.open) refresh();
      }
    };
  }

  function commands() {
    const command = (title, detail, open, keywords = "") => ({ title, detail, open, keywords });
    const move = (page) => () => ctx.go(page);
    return [
      command("New chat", layout.modifier + "+N", ctx.newChat, "conversation draft"),
      command(
        layout.compact() ? "Restore workspace" : "Float assistant",
        layout.modifier + "+Shift+Space",
        layout.flip,
        "compact window mini pin",
      ),
      command("Select model", "Assistant", () => ctx.picker(false), "AI provider effort"),
      command("Create image", "Create studio", () => ctx.go("studio", "image"), "generate"),
      command("Model library", "Browse models", () => ctx.openLibrary("browse"), "download"),
      command("Privacy & keys", "External access", move("privacy"), "settings api permissions"),
      command(
        "Appearance",
        "Themes and backgrounds",
        () => $("theme-shortcut").click(),
        "dark light settings",
      ),
      command(
        "Keyboard & layout",
        "Shortcuts and density",
        layout.settings,
        "settings global hotkey sidebar",
      ),
      command(
        "Customize menu",
        "Show, hide and reorder pages",
        ctx.customizeMenu,
        "settings sidebar navigation bar rearrange",
      ),
      command(
        "Profiles",
        "Privacy and saved chats",
        () => $("profiles").click(),
        "password restore backup lock",
      ),
      command("Compare models", "Assistant", () => ctx.picker(true), "multiple providers"),
      command("Hardware", "Model library", () => ctx.openLibrary("device"), "GPU CPU RAM"),
      command("LoRAs", "Model library", () => ctx.openLibrary("loras"), "adapters"),
      command("Text to speech", "Create studio", () => ctx.go("studio", "speech")),
      command("Getting started", "Guide and tips", () => $("guide").click(), "help"),
      ...Object.entries(ctx.pages)
        .filter(([page]) => !["privacy", "library"].includes(page) && $(page))
        .map(([page, title]) =>
          command(
            title,
            "Open workspace",
            move(page),
            page === "instructions" ? "settings response style preferences" : page,
          ),
        ),
    ];
  }

  function chats(term) {
    const matches = findChats(ctx.chats(), ctx.current(), $("prompt").value, term, ctx.filename());
    return matches.map((result) => ({
      ...result,
      open() {
        if (!result.chat) return ctx.go("chat");
        if (!ctx.chats().includes(result.chat)) throw Error("This chat is no longer available.");
        ctx.switchChat(result.chat);
        result.turn?.node.scrollIntoView({ block: "center" });
      },
    }));
  }

  async function localResults(term) {
    const lookups = [...providers];
    if (ctx.state.full)
      lookups.push([
        "Calendar",
        async () => {
          const { matches } = await ctx.api("planner-search", { query: term });
          return matches.map((entry) => ({
            title: entry.name,
            detail: [entry.day, entry.time, entry.kind].filter(Boolean).join(" · "),
            open: () => ctx.go("calendar", entry.day),
          }));
        },
      ]);
    for (const [key, label] of [
      ["vault", "Obsidian"],
      ["inbox", "Inbox"],
    ]) {
      const source = ctx[key]();
      if (!scopes.has(key) || !source?.searchable) continue;
      lookups.push([
        label,
        async () =>
          (await source.quickSearch(term)).map((entry) => ({
            ...entry,
            open: () => ctx.go(key, { quickHit: entry.id }),
          })),
      ]);
    }
    return Promise.all(
      lookups.map(async ([name, search]) => {
        try {
          return { rows: displayRows(name, await search(term)) };
        } catch {
          return { rows: [], failed: name };
        }
      }),
    );
  }

  function mark(index, scroll = true) {
    list.children[selected]?.setAttribute("aria-selected", "false");
    selected = index;
    const node = list.children[index];
    if (!node) return field.removeAttribute("aria-activedescendant");
    node.setAttribute("aria-selected", "true");
    field.setAttribute("aria-activedescendant", node.id);
    if (scroll) node.scrollIntoView({ block: "nearest" });
  }

  function draw(rows, pending, failed = []) {
    results = rows;
    list.replaceChildren(
      ...rows.map((entry, index) => {
        const option = box(
          "quick-row",
          icon(glyph[entry.group] || "folder", 18),
          box("grow", make("strong", "truncate", entry.title), box("hint truncate", entry.detail)),
          make("small", "", entry.group),
        );
        option.id = "quick-row-" + index;
        option.setAttribute("role", "option");
        option.setAttribute("aria-selected", "false");
        option.onclick = () => choose(index);
        return option;
      }),
    );
    mark(rows.length ? 0 : -1, false);
    if (!rows.length && !pending)
      list.append(hint("No matches. Try a shorter term or include a connected source."));
    status.textContent = pending
      ? "Searching locally…"
      : failed.length
        ? "Couldn’t search " + failed.join(", ")
        : rows.length + (rows.length === 1 ? " result" : " results") + " · Local only";
  }

  function refresh() {
    const turn = ++version;
    clearTimeout(timer);
    const text = field.value.trim();
    const commandsOnly = text.startsWith(">");
    const term = commandsOnly ? text.slice(1).trim() : text;
    const rows = displayRows("Actions", findCommands(commands(), term));
    const search = !!term && !commandsOnly;
    if (search) rows.push(...displayRows("Chats", chats(term)));
    list.scrollTop = 0;
    draw(rows, search);
    if (!search) return;
    timer = setTimeout(async () => {
      const groups = await localResults(term);
      if (version !== turn || !panel.open) return;
      const previous = selected;
      draw(
        [...rows, ...groups.flatMap((g) => g.rows)],
        false,
        groups.map((g) => g.failed).filter(Boolean),
      );
      if (previous > 0) mark(previous);
    }, 150);
  }

  async function choose(index) {
    const result = results[index];
    if (!result || !panel.open) return;
    dismissPalette();
    try {
      await result.open();
    } catch (error) {
      problem(error);
    }
  }

  function scope(key, label) {
    const enabled = !!ctx[key]()?.searchable;
    const button = btn(
      label,
      null,
      () => {
        if (scopes.has(key)) scopes.delete(key);
        else scopes.add(key);
        button.setAttribute("aria-pressed", String(scopes.has(key)));
        field.focus();
        refresh();
      },
      "quick-scope",
    );
    button.id = "quick-" + key;
    button.disabled = !enabled;
    button.title = enabled
      ? "Include this connected source for this search only"
      : "Connect " + label + " first";
    button.setAttribute("aria-pressed", "false");
    return button;
  }

  function show() {
    if (panel.open) return dismissPalette();
    if (launch.disabled || document.body.inert || document.querySelector("dialog[open]")) return;
    field = input(
      innerWidth < 530
        ? "Search Aether…"
        : ctx.state.full
          ? "Find a chat, event or command…"
          : "Find a chat or command…",
      "",
      "search",
    );
    field.maxLength = 128;
    field.id = "quick-find";
    for (const [key, value] of Object.entries({
      role: "combobox",
      "aria-label": "Search locally",
      "aria-expanded": "true",
      "aria-autocomplete": "list",
      "aria-controls": "quick-results",
    }))
      field.setAttribute(key, value);
    field.oninput = refresh;
    field.onkeydown = (event) => {
      if (event.isComposing) return;
      if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
        event.preventDefault();
        mark(moveSelection(event.key, selected, results.length));
      } else if (event.key === "Enter") {
        event.preventDefault();
        choose(selected);
      }
    };
    list = box("quick-results");
    list.id = "quick-results";
    list.setAttribute("role", "listbox");
    list.setAttribute("aria-label", "Local matches");
    status = hint();
    status.setAttribute("role", "status");
    panel.replaceChildren(
      box("row quick-query", icon("search"), field, tool("Close search", "close", dismissPalette)),
      box(
        "row quick-sources",
        hint("Also search"),
        scope("vault", "Obsidian"),
        scope("inbox", "Inbox"),
        spacer(),
        tool("Keyboard & layout", "sliders", () => {
          dismissPalette();
          layout.settings().catch(problem);
        }),
      ),
      list,
      box("row quick-footer", status, hint("↑ ↓  Move   ·   Enter  Open   ·   Esc  Close")),
    );
    refresh();
    panel.showModal();
    field.focus();
  }

  launch.onclick = show;
  panel.oncancel = (event) => {
    event.preventDefault();
    dismissPalette();
  };
  panel.onclose = () => {
    if (!panel.open && field) dismissPalette();
  };
  panel.onclick = (event) => {
    if (event.target === panel) {
      const rect = panel.getBoundingClientRect();
      if (
        event.clientX < rect.left ||
        event.clientX > rect.right ||
        event.clientY < rect.top ||
        event.clientY > rect.bottom
      )
        dismissPalette();
    }
  };
  document.addEventListener(
    "keydown",
    (event) => {
      // Native search fields otherwise consume Escape to clear just the query,
      // leaving private source selections and results open.
      if (panel.open && event.key === "Escape" && !event.isComposing) {
        event.preventDefault();
        event.stopImmediatePropagation();
        dismissPalette();
        return;
      }
      if (
        document.body.inert ||
        event.repeat ||
        event.isComposing ||
        event.altKey ||
        !(event.ctrlKey || event.metaKey)
      )
        return;
      if (!event.shiftKey && event.key.toLowerCase() === "k") {
        if (!panel.open && document.querySelector("dialog[open]")) return;
        event.preventDefault();
        show();
      } else if (event.shiftKey && event.code === "Space" && !layout.registered()) {
        if (document.querySelector("dialog[open]")) return;
        event.preventDefault();
        layout.flip();
      } else if (panel.open && event.key === ",") {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    },
    true,
  );
  window.addEventListener("aether-expired", dismissPalette);

  return {
    register,
    restore: layout.restore,
    compact: layout.compact,
    dismiss() {
      dismissPalette();
      layout.dismiss();
    },
  };
}
