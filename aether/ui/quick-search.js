// Search current in-memory text. Never parse file bodies, rendered HTML or instructions.
const clean = (text) =>
  typeof text === "string"
    ? text
        .replace(/[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/gu, "")
        .replace(/\s+/gu, " ")
        .trim()
    : "";
const fold = (text) => clean(text).toLowerCase();

export function findCommands(commands, term) {
  const query = fold(term);
  if (!query) return commands.slice(0, 8);
  const words = query.split(" ");
  const rank = (row) => {
    const title = fold(row.title);
    if (title === query) return 0;
    if (title.startsWith(query)) return 1;
    if (title.includes(query)) return 2;
    const context = fold([row.title, row.keywords, row.detail].join(" "));
    return words.every((word) => context.includes(word)) ? 3 : 4;
  };
  return commands
    .map((item) => ({ item, score: rank(item) }))
    .filter(({ score }) => score < 4)
    .sort((a, b) => a.score - b.score)
    .slice(0, 10)
    .map(({ item }) => item);
}

function excerpt(value, query) {
  const text = clean(value);
  const index = text.toLowerCase().indexOf(query);
  if (index < 0) return "";
  const start = Math.max(0, index - 32);
  return (
    (start > 0 ? "…" : "") + text.slice(start, start + 144) + (start + 144 < text.length ? "…" : "")
  );
}

export function draftTitle(text, filename) {
  return "Draft · " + (text?.trim().slice(0, 55) || filename || "New chat");
}

export function findChats(chats, current, prompt, term, filename) {
  const query = fold(term);
  if (!query) return [];
  const results = [];
  if (!current) {
    const fresh = excerpt(prompt, query);
    if (fresh) results.push({ title: "Current draft", detail: fresh, chat: null });
  }
  for (const chat of chats) {
    const text = chat === current ? prompt : chat.draft?.text;
    const draft = excerpt(text, query);
    // An unsent draft can be edited or emptied after it first appeared in Recents.
    // Never use a previous title as a second copy of its contents.
    const title = chat.turns.length
      ? chat.name || "Conversation"
      : draftTitle(text, chat === current ? filename : chat.draft?.attachment?.name);
    let hit = draft && { title, detail: "Draft · " + draft, chat };
    // Search visible conversation text only. turn.prompt may also contain an
    // attachment that is not shown in chat. Keep that field out of the index.
    for (let i = chat.turns.length - 1; !hit && i >= 0; i--) {
      const turn = chat.turns[i];
      const sources = [turn.visiblePrompt, ...turn.answers.map((a) => a.text)];
      for (const source of sources) {
        const detail = excerpt(source, query);
        if (detail) {
          hit = { title, detail, chat, turn };
          break;
        }
      }
    }
    if (hit) results.push(hit);
    else if (fold(title).includes(query)) results.push({ title, detail: "Open conversation", chat });
    if (results.length === 12) break;
  }
  return results;
}

export function displayRows(group, rows) {
  if (!Array.isArray(rows)) return [];
  return rows.slice(0, 12).flatMap((item) => {
    const title = clean(item?.title);
    if (!title || typeof item.open !== "function") return [];
    return [
      {
        group: clean(group).slice(0, 32),
        title: title.slice(0, 180),
        detail: clean(item.detail).slice(0, 180),
        open: item.open,
      },
    ];
  });
}

export function moveSelection(key, selected, count) {
  if (!count) return -1;
  if (key === "Home") return 0;
  if (key === "End") return count - 1;
  return (selected + (key === "ArrowUp" ? -1 : 1) + count) % count;
}
