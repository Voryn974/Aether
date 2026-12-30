// Choose which pages the menus show and in what order. The buttons in
// index.html are the standard menus: their order, and `hidden` for optional ones.
import { $, box, btn, closeModal, group, hint, make, modal, problem, stack, tool } from "./kit.js";
import { icon } from "./icons.js";
import { arrange, move, pack } from "./menu-plan.js";

const about = {
  daily: "The top of the narrow menu on Today, Calendar and your other daily pages.",
  tools: "The lower part of the same narrow menu. Add any AI page you use often.",
  assistant: "The sidebar beside Assistant and the other AI pages.",
};

export function initMenu({ api, pages }) {
  const menus = Array.from(document.querySelectorAll("nav[data-menu]"), (nav) => {
    const buttons = new Map(
      Array.from(nav.querySelectorAll("[data-screen]"), (node) => [node.dataset.screen, node]),
    );
    const defaults = Array.from(buttons, ([id, node]) => ({
      id,
      hidden: node.hidden,
      locked: id === "chat",
    }));
    return {
      id: nav.dataset.menu,
      label: nav.dataset.menuLabel,
      nav,
      buttons,
      defaults,
      items: arrange(defaults),
    };
  });
  let saved = {},
    saving = Promise.resolve();

  function paint(menu) {
    for (const { id, hidden } of menu.items) {
      const node = menu.buttons.get(id);
      node.hidden = hidden;
      menu.nav.append(node);
    }
    menu.nav.hidden = menu.items.every((item) => item.hidden);
  }

  function apply(document) {
    saved = document;
    for (const menu of menus) {
      menu.items = arrange(menu.defaults, saved[menu.id]);
      paint(menu);
    }
  }

  // Changes apply at once. Saves run one at a time so the last one wins.
  function save() {
    saving = saving.then(async () => {
      const next = { ...saved };
      for (const menu of menus) {
        const packed = pack(menu.defaults, menu.items, saved[menu.id]);
        if (packed) next[menu.id] = packed;
        else delete next[menu.id];
      }
      try {
        saved = await api("menu-save", next);
      } catch (error) {
        apply(saved);
        if ($("menu-items")) draw(shown);
        problem(error);
      }
    });
    return saving;
  }

  let shown = menus[0].id;
  const status = hint();
  status.id = "menu-status";
  status.setAttribute("role", "status");

  function itemRow(menu, list, item) {
    const name = pages[item.id];
    const { locked } = menu.defaults.find((entry) => entry.id === item.id);
    const place = () => menu.items.findIndex((entry) => entry.id === item.id);
    const grip = box("menu-grip", icon("menu", 16));
    grip.title = "Drag to reorder";
    const up = tool("Move " + name + " up", "up", () => shift(-1));
    const down = tool("Move " + name + " down", "down", () => shift(1));
    const toggle = make("button", "switch");
    toggle.type = "button";
    toggle.setAttribute("role", "switch");
    toggle.setAttribute("aria-label", "Show " + name);
    toggle.disabled = locked;
    if (locked) toggle.title = "Assistant always stays in the menu";
    const line = box(
      "menu-item",
      grip,
      icon(menu.buttons.get(item.id).dataset.icon, 18),
      box("grow truncate", name),
      up,
      down,
      toggle,
    );
    line.dataset.item = item.id;

    function refresh() {
      const { hidden } = menu.items[place()];
      line.classList.toggle("off", hidden);
      toggle.classList.toggle("enabled", !hidden);
      toggle.setAttribute("aria-checked", String(!hidden));
      up.disabled = place() === 0;
      down.disabled = place() === menu.items.length - 1;
    }
    line.refresh = refresh;

    // Move the neighbors, never this row, so it keeps focus and the pointer.
    function settle(to) {
      const from = place();
      if (to === from) return;
      const others = Array.from(list.children).filter((node) => node !== line);
      if (to > from) line.before(...others.slice(from, to));
      else line.after(...others.slice(to, from));
      menu.items = move(menu.items, item.id, to);
    }
    function finish() {
      for (const node of list.children) node.refresh();
      paint(menu);
      status.textContent = name + " is now " + (place() + 1) + " of " + menu.items.length + ".";
      save();
    }
    function shift(step) {
      settle(place() + step);
      finish();
      const pressed = step < 0 ? up : down;
      (pressed.disabled ? (step < 0 ? down : up) : pressed).focus();
    }
    toggle.onclick = () => {
      const hidden = !menu.items[place()].hidden;
      menu.items = menu.items.map((entry) => (entry.id === item.id ? { ...entry, hidden } : entry));
      refresh();
      paint(menu);
      status.textContent =
        name + (hidden ? " is hidden. Search can still open it." : " is in the menu.");
      save();
    };

    let start = -1;
    grip.onpointerdown = (event) => {
      if (event.button !== 0) return;
      event.preventDefault();
      start = place();
      grip.setPointerCapture(event.pointerId);
      line.classList.add("dragging");
    };
    grip.onpointermove = (event) => {
      if (start < 0) return;
      const others = Array.from(list.children).filter((node) => node !== line);
      settle(
        others.filter((node) => {
          const { top, height } = node.getBoundingClientRect();
          return top + height / 2 < event.clientY;
        }).length,
      );
      line.scrollIntoView({ block: "nearest" });
    };
    grip.onpointerup = grip.onpointercancel = (event) => {
      if (start < 0) return;
      if (event.type === "pointercancel") settle(start);
      const moved = place() !== start;
      start = -1;
      line.classList.remove("dragging");
      if (moved) finish();
    };
    refresh();
    return line;
  }

  function draw(id) {
    shown = id;
    const menu = menus.find((entry) => entry.id === id);
    const list = box("menu-items");
    list.id = "menu-items";
    list.setAttribute("role", "group");
    list.setAttribute("aria-label", menu.label);
    list.append(...menu.items.map((item) => itemRow(menu, list, item)));
    status.textContent = "";
    const reset = btn(
      "Restore standard menu",
      "refresh",
      () => {
        menu.items = arrange(menu.defaults);
        paint(menu);
        draw(id);
        status.textContent = menu.label + " restored.";
        $("menu-reset").focus();
        save();
      },
      "subtle",
    );
    reset.id = "menu-reset";
    const tabs =
      menus.length > 1
        ? group(
            menus.map((entry) => [entry.id, entry.label]),
            id,
            (next) => {
              draw(next);
              document.querySelector("#dialog .tabs .chosen").focus();
            },
          )
        : null;
    modal(
      "Customize menu",
      stack(
        ...[
          tabs,
          hint(about[id] + " Drag an item or use its arrows. Hidden pages still open from Search."),
          list,
          status,
        ].filter(Boolean),
      ),
      [reset, btn("Done", null, closeModal, "primary")],
      "menu-editor",
    );
  }

  function open() {
    // Start with the menu that is on screen.
    const visible = menus.find((menu) => menu.nav.getClientRects().length);
    draw((visible || menus.find((menu) => menu.id === "assistant")).id);
  }
  for (const button of document.querySelectorAll("[data-customize-menu]")) button.onclick = open;

  return {
    open,
    async load() {
      // An unreadable menu must never keep a workspace from opening.
      apply(await api("menu").catch(() => ({})));
    },
  };
}
