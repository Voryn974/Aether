import { $, box, btn, closeModal, heading, hint, make, modal, row, spacer, stack } from "./kit.js";
import { activityLog, duration, operation } from "./activity-log.js";

// One observer per workspace. The original tool still owns its request,
// response stream and Stop control. This view never polls a job itself.
export function initActivity() {
  const toggle = $("activity-toggle"),
    count = $("activity-count");
  const log = activityLog(changed);
  let panel, redraw, peek, clock, lookup;
  let reveal = false;

  function time(item) {
    const label = make("span", "act-time", duration((item.ended ?? Date.now()) - item.started));
    label.title = "Started " + new Date(item.started).toLocaleString();
    if (item.ended === undefined) label.dataset.since = String(item.started);
    return label;
  }

  function tick() {
    const visible = document.querySelectorAll(
      "#agents:not([hidden]) .act-time[data-since], #dialog[open] .act-time[data-since]",
    );
    for (const node of visible) node.textContent = duration(Date.now() - Number(node.dataset.since));
    clearTimeout(clock);
    if (visible.length) clock = setTimeout(tick, 1000);
  }

  function itemRow(item, locate) {
    const owner = locate?.(item.roleId);
    const block = box(
      "act-line",
      box(
        "grow",
        make("strong", "", owner?.name || (item.roleId ? "Agent " + item.roleId : item.area)),
        hint((owner?.group || item.title) + " · " + item.route),
      ),
      make("span", "act-phase", item.state),
      time(item),
    );
    if (owner?.open) block.append(btn("Open", null, owner.open, "subtle"));
    return block;
  }

  function summary(container) {
    const running = log.running();
    const latest = log.recent().slice(0, 5);
    const resolve = reveal ? lookup : undefined;
    container.replaceChildren(
      heading(running.length ? "In progress · " + running.length : "Nothing is running"),
      ...running.map((v) => itemRow(v, resolve)),
      ...(latest.length ? [heading("Recent"), ...latest.map((v) => itemRow(v, resolve))] : []),
      hint(
        "Open Agents → Activity to see assignments and personal notes. Some tools stop when you leave their page.",
      ),
    );
  }

  function changed() {
    const active = log.running().length;
    count.hidden = active === 0;
    count.textContent = active > 99 ? "99+" : String(active);
    toggle.title = active ? "Activity · " + active + " in progress" : "Activity";
    toggle.setAttribute("aria-label", toggle.title);
    if (panel?.isConnected && !$("agents").hidden) redraw();
    if (peek?.isConnected && $("dialog").open) summary(peek);
    tick();
  }

  toggle.onclick = () => {
    if (document.querySelector("dialog[open]")) return;
    peek = stack();
    peek.id = "activity-summary";
    reveal = false;
    const here = peek;
    $("dialog").addEventListener(
      "close",
      () => {
        if ($("dialog").open && here.isConnected) return;
        here.replaceChildren();
        if (peek === here) {
          reveal = false;
          peek = null;
        }
      },
      { once: true },
    );
    const names = btn("Show agent and workspace names", "agents", () => {
      reveal = !reveal;
      names.setAttribute("aria-pressed", String(reveal));
      names.textContent = reveal ? "Hide names" : "Show agent and workspace names";
      summary(peek);
    });
    names.id = "activity-names";
    names.setAttribute("aria-pressed", "false");
    names.hidden = ![...log.running(), ...log.recent().slice(0, 5)].some((v) => v.roleId);
    summary(peek);
    modal("Activity", peek, [names, btn("Close", null, closeModal, "primary")]);
    tick();
  };

  // Called even if navigation happens without another model event.
  function detach() {
    panel = redraw = null;
    tick();
  }
  function attach(node, update) {
    panel = node;
    redraw = update;
    changed();
  }
  function clear() {
    peek?.replaceChildren();
    panel = redraw = peek = null;
    reveal = false;
    log.clear();
    clearTimeout(clock);
  }

  function monitor(area, action, mode, cloud) {
    const meta = operation(area, action, mode, cloud);
    return meta ? log.start(meta) : null;
  }

  function recent(locate) {
    const list = log.recent();
    if (!list.length) return null;
    const erase = btn("Clear recent", "trash", () => log.clear(true), "subtle");
    erase.id = "act-forget";
    return box(
      "act-section",
      row(heading("Recent activity"), spacer(), erase),
      ...list.map((item) => itemRow(item, locate)),
      hint("Up to 40 finished tasks this session. Clearing the list leaves drafts and notes intact."),
    );
  }

  changed();
  return {
    log,
    time,
    tick,
    itemRow,
    recent,
    attach,
    detach,
    monitor,
    clear,
    identify(resolve) {
      lookup = resolve;
    },
  };
}
