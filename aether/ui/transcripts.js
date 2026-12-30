// The chat UI can contain expanded files, project context and prompt instructions.
// Persist only this deliberately small schema after a completed answer.
import { api } from "./desktop-api.js";
import { problem } from "./kit.js";

function identifier() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}

let queue = Promise.resolve();
let enabled = false;
let generation = 0;

function sequence(task) {
  const result = queue.then(task);
  queue = result.catch(() => {});
  return result;
}

function recover({ id, project, turns }) {
  return {
    id,
    project,
    name: turns[0].question.slice(0, 65),
    pending: [],
    turns: turns.map(({ id: turnId, question, answers, time }) => ({
      id: turnId,
      visiblePrompt: question,
      question,
      prompt: question,
      time,
      answers: answers.map(({ text, source, truncated, unedited }) => ({
        text,
        truncated: truncated === true,
        // Without this flag the approved text is unknown, so Cloud context skips the turn.
        approved: unedited === true ? question : undefined,
        source,
        target: { provider: source.provider, identity: source.identity, model: source.identity },
      })),
    })),
  };
}

export const transcripts = {
  recover,
  get enabled() {
    return enabled;
  },
  async load() {
    const snapshot = await api("chat-history");
    enabled = snapshot.enabled;
    return snapshot.chats.map(recover);
  },
  async change(options) {
    const status = await sequence(() => api("profile-options", { options, confirm: true }));
    if (enabled !== status.options.history) generation++;
    enabled = status.options.history;
    return status;
  },
  // Capture consent at dispatch. Enabling history later cannot capture that turn.
  recorder(chat, question) {
    if (!enabled) return () => {};
    const version = generation;
    const id = identifier();
    chat.id ||= identifier();
    return (results) => {
      if (!enabled || version !== generation || chat.discarding) return;
      const answers = results
        .filter((answer) => answer.text?.trim())
        .map(({ text, source, truncated, approved }) => ({
          text,
          source,
          ...(truncated ? { truncated: true } : {}),
          ...(approved === question ? { unedited: true } : {}),
        }));
      if (!answers.length) return;
      const record = {
        id: chat.id,
        project: chat.project || "",
        confirm: true,
        turn: { id, question, answers },
      };
      sequence(() => api("chat-record", record)).catch(problem);
    };
  },
  async forget(chat) {
    if (!chat.id) return;
    chat.discarding = true;
    try {
      await sequence(() => api("chat-forget", { id: chat.id, confirm: true }));
    } catch (error) {
      delete chat.discarding;
      throw error;
    }
  },
  associate(chats) {
    const rows = chats.filter((c) => c.id && !c.discarding);
    if (!rows.length) return Promise.resolve();
    const projects = Object.fromEntries(rows.map((c) => [c.id, c.project || ""]));
    return sequence(() => api("chat-associate", { projects, confirm: true }));
  },
  async erase() {
    generation++;
    await sequence(() => api("chat-erase", { confirm: true }));
  },
  revokePending() {
    generation++;
  },
  flush() {
    return queue;
  },
};
