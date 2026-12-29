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

export function modelStack(sources, open) {
  const button = document.createElement("button");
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
