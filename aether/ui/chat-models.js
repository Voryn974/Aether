// Keep the selected name and identity with each answer. The running GGUF,
// provider catalog and the next selection can all change during a chat.
import { icon } from "./icons.js";

export function answerSource(target, provider, label) {
  return {
    provider: target.provider,
    identity: target.identity || target.model,
    name: provider.name,
    model: label,
    local: !!provider.local,
  };
}

export function chatModels(turns) {
  const models = new Map();
  for (const turn of turns) {
    for (const { source, text } of turn.answers) {
      if (!source || !text?.trim()) continue;
      const key = JSON.stringify([source.provider, source.identity]);
      if (!models.has(key)) models.set(key, { ...source, replies: 0 });
      models.get(key).replies++;
    }
  }
  return [...models.values()];
}

export function sourceLabel(source) {
  return [source.name, source.model, source.local ? "Local" : "Cloud"].join(" · ");
}

const symbols = new Map([
  ["openai", ["model-openai", "mint"]],
  ["anthropic", ["model-claude", "orange"]],
  ["gemini", ["model-gemini", "blue"]],
]);

export function modelMark(source) {
  const [glyph, tone] =
    symbols.get(source.provider) || (source.local ? ["chip", "violet"] : ["cloud", "blue"]);
  const dot = document.createElement("span");
  dot.className = "model-mark " + tone;
  dot.title = sourceLabel(source);
  dot.setAttribute("aria-hidden", "true");
  dot.append(icon(glyph, 16));
  return dot;
}

// A reply can finish while a row, its open menu or a different page has
// focus. Refresh only the mounted rows for that conversation. Weak keys let
// removed rows and their closures go without keeping a chat-to-DOM cache.
const rows = new WeakMap();

export function bindChatRow(row, chat, showModels, paint) {
  const refresh = () => {
    const sources = chatModels(chat.turns);
    const prior = row.querySelector(".model-stack");
    if (!sources.length) prior?.remove();
    const details = sources.length
      ? modelStack(sources, () => showModels(chat, sources), prior)
      : null;
    paint(sources, details);
  };
  row.dataset.chatRow = "";
  rows.set(row, { chat, refresh });
  refresh();
}

export function refreshChatRows(chat) {
  for (const row of document.querySelectorAll("[data-chat-row]")) {
    const view = rows.get(row);
    if (view?.chat === chat) view.refresh();
  }
}

// No model, chat or error text belongs in the live announcement.
export function replySummary(total, failed, stopped, truncated = 0) {
  if (total === 1)
    return stopped
      ? "Reply stopped."
      : failed
        ? "Reply failed."
        : truncated
          ? "Reply cut off at the length limit."
          : "Reply ready.";
  return [
    (total - failed - stopped) + " of " + total + " replies ready.",
    failed && failed + " failed.",
    stopped && stopped + " stopped.",
    truncated && truncated + " cut off at the length limit.",
  ].filter(Boolean).join(" ");
}

export function modelStack(sources, open, previous) {
  const button = previous || document.createElement("button");
  if (previous) button.replaceChildren();
  button.type = "button";
  button.className = "model-stack";
  const names = sources.map(sourceLabel);
  button.setAttribute("aria-label", "Models used · " + names.join(", "));
  button.setAttribute("aria-haspopup", "dialog");
  button.title = "Models used\n" + names.join("\n");
  button.onclick = open;
  const count = sources.length > 3 ? 2 : sources.length;
  for (const source of sources.slice(0, count)) button.append(modelMark(source));
  if (sources.length > count) {
    const more = document.createElement("span");
    more.className = "model-mark more";
    more.textContent = "+" + (sources.length - count);
    more.setAttribute("aria-hidden", "true");
    button.append(more);
  }
  return button;
}
