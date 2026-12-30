// The compact assistant uses the same desktop web view and chat composer.
import {
  $,
  box,
  btn,
  closeModal,
  commitButton,
  confirmAction,
  field,
  heading,
  hint,
  make,
  modal,
  para,
  problem,
  row,
  select,
  stack,
  toast,
} from "./kit.js";

function sidebarGrip() {
  const sidebar = $("sidebar");
  const grip = box("quick-grip");
  grip.tabIndex = 0;
  grip.setAttribute("role", "separator");
  grip.setAttribute("aria-label", "Sidebar width");
  grip.setAttribute("aria-controls", "sidebar");
  grip.setAttribute("aria-orientation", "vertical");
  grip.title = "Resize sidebar · Arrow keys to adjust · Double-click to reset";
  sidebar.after(grip);
  let width;
  function resize(value) {
    const max = Math.max(206, Math.min(354, innerWidth - 670));
    const body = document.body;
    width = value;
    if (width) {
      width = Math.max(206, Math.min(max, Math.round(width)));
      body.style.setProperty("--sidebar", width + "px");
    } else body.style.removeProperty("--sidebar");
    grip.setAttribute("aria-valuemin", "206");
    grip.setAttribute("aria-valuemax", String(max));
    grip.setAttribute(
      "aria-valuenow",
      String(width || parseInt(getComputedStyle(body).getPropertyValue("--sidebar"))),
    );
  }
  const reset = () => resize(null);
  grip.onpointerdown = (event) => {
    if (event.button !== 0) return;
    grip.setPointerCapture(event.pointerId);
    grip.focus();
  };
  grip.onpointermove = (event) => {
    if (grip.hasPointerCapture(event.pointerId)) resize(event.clientX);
  };
  grip.ondblclick = reset;
  grip.onkeydown = (event) => {
    if (event.key === "Home") resize(206);
    else if (event.key === "End") resize(354);
    else if (event.key === "Enter") reset();
    else if (event.key === "ArrowLeft" || event.key === "ArrowRight")
      resize(sidebar.offsetWidth + (event.key === "ArrowLeft" ? -10 : 10));
    else return;
    event.preventDefault();
  };
  window.addEventListener("resize", () => {
    if (innerWidth >= 960) resize(width);
  });
  reset();
  return reset;
}

function paneNavigation(ctx) {
  const header = document.querySelector("#shell > header");
  const main = document.querySelector("main");
  const tips = $("tips-panel");
  const visible = (node) =>
    node &&
    !node.disabled &&
    !node.closest("[hidden], [inert]") &&
    node.getClientRects().length &&
    getComputedStyle(node).visibility === "visible";

  document.addEventListener("keydown", (event) => {
    if (
      event.key !== "F6" ||
      event.defaultPrevented ||
      event.isComposing ||
      event.altKey ||
      event.ctrlKey ||
      event.metaKey ||
      document.body.inert
    )
      return;
    event.preventDefault();
    if (event.repeat || document.querySelector("dialog[open]")) return;

    // Read the current layout on each press. Collapsing the sidebar, floating
    // Assistant or switching to the planner changes which controls exist.
    const nav = document.body.dataset.workspace === "planner" ? $("rail") : $("sidebar");
    // The current page may be hidden from a customized menu.
    const current = nav?.querySelector("nav [aria-current=page]");
    const groups = [
      [nav, visible(current) ? current : Array.from(nav?.querySelectorAll("nav button") || []).find(visible)],
      [header, Array.from(header.querySelectorAll("button")).find(visible)],
    ];
    if (ctx.active() === "chat") {
      groups.push([$("messages"), $("messages")], [$("chatfoot"), $("prompt")]);
    } else {
      groups.push([main, main]);
    }
    groups.push([tips, $("tips-close")]);
    const panes = groups.filter(([, target]) => visible(target));
    if (!panes.length) return;
    const here = panes.findIndex(([pane]) => pane.contains(document.activeElement));
    const start = here < 0 && event.shiftKey ? 0 : here;
    const step = event.shiftKey ? -1 : 1;
    const [pane, target] = panes[(start + step + panes.length) % panes.length];
    // A narrow Tips overlay can otherwise cover the next keyboard target.
    if (pane !== tips && !tips.hidden && getComputedStyle(tips).position === "fixed")
      ctx.hideTips();
    target.focus();
  });
}

export function initQuickLayout(ctx) {
  paneNavigation(ctx);
  const modifier = navigator.platform.startsWith("Mac") ? "⌘" : "Ctrl";
  const keys = modifier + "+Shift+Space";
  const resetSidebar = sidebarGrip();
  const toggle = $("quick-toggle");
  let native = null,
    changing = false,
    generation = 0;

  function paint(active) {
    document.body.classList.toggle("quick-mini", active);
    toggle.setAttribute("aria-pressed", String(active));
    const label = active ? "Restore workspace" : "Float assistant";
    toggle.setAttribute("aria-label", label);
    toggle.title = label + " (" + keys + ")";
  }

  async function command(action, extra = {}) {
    const version = generation;
    const request = { action, ...extra };
    if (action !== "status") {
      const previous = native || (await command("status"));
      if (!previous || version !== generation) return;
      request.revision = previous.revision;
    }
    const reply = await ctx.api("quick-window", request);
    if (version !== generation) return;
    native = reply;
    return native;
  }

  async function change(active) {
    if (changing || toggle.disabled || document.body.inert) return;
    changing = true;
    const version = generation;
    try {
      if (active) {
        ctx.hideTips();
        await ctx.go("chat");
        if (version !== generation || ctx.active() !== "chat") return;
      }
      const result = await command(active ? "compact" : "restore");
      if (!result) return;
      paint(result.compact);
      $("prompt").focus();
      $("messages").scrollTop = $("messages").scrollHeight;
    } finally {
      if (version === generation) changing = false;
    }
  }

  // A reviewed handoff must restore its destination while the review stays
  // open. Only manual toggles can interrupt an unrelated dialog.
  const flip = () => {
    if (!document.querySelector("dialog[open]")) return change(!native?.compact).catch(problem);
  };
  toggle.onclick = flip;
  toggle.setAttribute("aria-keyshortcuts", "Control+Shift+Space Meta+Shift+Space");
  window.addEventListener("aether-compact", () => {
    if (native?.registered) flip();
  });

  function dismiss() {
    generation++;
    changing = false;
    const previous = native;
    native = null;
    paint(false);
    resetSidebar();
    document.body.classList.remove("quick-dense");
    if (previous)
      ctx.api("quick-window", { action: "dismiss", revision: previous.revision }).catch(() => {});
  }

  async function settings() {
    const version = generation;
    const compact = document.body.classList.contains("quick-dense");
    const size = select(
      [
        ["standard", "Comfortable"],
        ["dense", "Compact"],
      ],
      compact ? "dense" : "standard",
    );
    size.id = "quick-density";
    size.onchange = () => document.body.classList.toggle("quick-dense", size.value === "dense");
    const global = stack(hint("Checking desktop shortcut support…"));
    modal(
      "Keyboard & layout",
      stack(
        heading("While Aether has focus"),
        row(para("Search and commands"), make("kbd", "", modifier + "+K")),
        row(para("Next pane"), make("kbd", "", "F6")),
        row(para("Previous pane"), make("kbd", "", "Shift+F6")),
        hint("Jump between navigation, the top bar, the page and open Tips. In chat, Shift+F6 from the message box goes to the conversation."),
        row(para("Float or restore Assistant"), make("kbd", "", keys)),
        hint("The floating view uses the same chat, draft, model selection and approval rules."),
        global,
        field("Session density", size),
        hint("On wide screens, drag the sidebar edge or focus it and use the arrow keys."),
        btn("Reset sidebar width", "side", resetSidebar, "subtle"),
      ),
      [btn("Done", null, closeModal, "primary")],
    );
    const result = await command("status");
    if (!result || !global.isConnected || !$("dialog").open) return;
    if (!result.globalAvailable) {
      global.replaceChildren(
        hint(
          "System-wide activation is available on Windows only. These shortcuts work inside Aether.",
        ),
      );
      return;
    }
    const button = commitButton(
      result.registered ? "Disable Windows shortcut" : "Enable Windows shortcut",
      "expand",
      async () => {
        if (!result.registered) {
          const approved = await confirmAction(
            "Reserve Ctrl+Shift+Space?",
            stack(
              para(
                "Windows will let this shortcut show your current chat over other apps. Your messages may be visible to others on screen.",
              ),
              hint(
                "Aether registers this one combination. No key logging. The shortcut ends when disabled, the session clears or Aether exits.",
              ),
            ),
            "Enable for this session",
          );
          if (version !== generation) return;
          if (!approved) return settings();
        }
        const response = await command(
          result.registered ? "unregister" : "register",
          result.registered ? {} : { confirm: true },
        );
        if (!response) return;
        if (!document.querySelector("dialog[open]") || global.isConnected) await settings();
        toast(response.registered ? "Windows shortcut enabled." : "Windows shortcut disabled.");
      },
      "secondary",
    );
    global.replaceChildren(
      heading("Windows shortcut · " + (result.registered ? "On" : "Off")),
      hint("Use Ctrl+Shift+Space while another app has focus. Aether must be running."),
      button,
    );
  }

  paint(false);
  return {
    modifier,
    flip,
    settings,
    dismiss,
    compact: () => !!native?.compact,
    registered: () => !!native?.registered,
    restore: () => (native?.compact ? change(false) : undefined),
  };
}
