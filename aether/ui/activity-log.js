// A small, memory-only index of work the user actually started. Never put a
// prompt, result, error body, filename or credentials into an activity record.
const areas = new Map([
  ["chat", "Assistant"],
  ["committee", "Committee"],
  ["studio", "Create studio"],
  ["market", "Market desk"],
  ["inbox", "Inbox"],
  ["vault", "Obsidian"],
  ["voice", "Voice"],
  ["planner", "Planner"],
  ["library", "Model library"],
]);
const modes = new Map([
  ["speech", "Speech synthesis"],
  ["audio", "Audio generation"],
  ["video", "Video generation"],
  ["image", "Image generation"],
  ["chat", "Writing a response"],
]);
const kinds = new Map([
  ["committee-run", "Local model group"],
  ["training-run", "LoRA training"],
  ["render-check", "Render benchmark"],
  ["chat-check", "Chat benchmark"],
  ["check-copies", "Checking duplicate files"],
  ["start", "Starting a local model"],
  ["download", "Model download"],
  ["checkpoint-import", "Model import"],
  ["market-fetch", "Price research"],
  ["market-news", "News research"],
  ["market-sentiment", "Sentiment research"],
]);

export function operation(area, action, mode, cloud = false) {
  if (!areas.has(area)) return null;
  const title = action === "generate" ? modes.get(mode) : kinds.get(action);
  if (!title) return null;
  // Do not reveal the identity of participants in blind comparisons.
  const external = action === "download" || action.startsWith("market-");
  const route = external ? "Public data" : cloud && action === "generate" ? "Cloud" : "Local";
  return { area: areas.get(area), title, route };
}

// Some batch APIs return partial results in a successful transport response.
// Keep only the outcome. Never attach an error message or payload to a row.
export function outcomeFor(answer) {
  if (answer?.cancelled) return "Cancelled";
  if (answer?.error) return "Failed";
  if (answer?.errors?.length) return answer.snapshots?.length ? "Check result" : "Failed";
  if (answer?.answers?.some((reply) => reply.error)) {
    return answer.answers.every((reply) => reply.error) ? "Failed" : "Check result";
  }
  if (answer?.warnings?.length) return "Check result";
  return "Completed";
}

export function duration(milliseconds) {
  const seconds = Math.max(0, Math.floor(milliseconds / 1000));
  if (seconds < 60) return seconds + "s";
  if (seconds < 3600)
    return Math.floor(seconds / 60) + "m " + String(seconds % 60).padStart(2, "0") + "s";
  return Math.floor(seconds / 3600) + "h " + Math.floor((seconds % 3600) / 60) + "m";
}

export function activityLog(changed, now = Date.now) {
  const active = new Map();
  let recent = [],
    next = 0;
  function start({ area, title, route, roleId, state: initial = "Working" }) {
    const id = ++next;
    const item = { id, area, title, route, roleId, state: initial, started: now() };
    active.set(id, item);
    changed();
    return {
      id,
      stage(state) {
        if (!active.has(id) || item.state === state) return;
        item.state = state;
        changed();
      },
      finish(state) {
        if (!active.delete(id)) return;
        recent = [{ ...item, state, ended: now() }, ...recent.slice(0, 39)];
        changed();
      },
    };
  }
  function forget(roleId) {
    for (const item of active.values()) if (item.roleId === roleId) active.delete(item.id);
    recent = recent.filter((item) => item.roleId !== roleId);
    changed();
  }
  function clear(historyOnly = false) {
    if (!historyOnly) active.clear();
    recent = [];
    changed();
  }
  return {
    start,
    forget,
    clear,
    running: () => Array.from(active.values()),
    recent: () => recent.slice(),
  };
}
