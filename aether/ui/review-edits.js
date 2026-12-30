// Session-only memory of text the user changed in a cloud review. Reopening a
// review starts from that copy, never the original. It grants no permission.
import { suggestRedactions } from "./redact.js";

const flagged = (text) => Object.keys(suggestRedactions(text).counts).length > 0;

export function createEdits() {
  let saved = new Map();
  let redacted = new Set();
  const entries = (kind) => {
    if (!saved.has(kind)) saved.set(kind, new Map());
    return saved.get(kind);
  };
  return {
    // Excerpts and drafts can change between reviews. If everything the local
    // check flags was removed last time, start the new text the same way.
    read(kind, source) {
      return (
        entries(kind).get(source) ?? (redacted.has(kind) ? suggestRedactions(source).text : source)
      );
    },
    save(kind, source, text) {
      entries(kind).set(source, text);
      if (!flagged(source)) return;
      if (flagged(text)) redacted.delete(kind);
      else redacted.add(kind);
    },
    clear() {
      saved = new Map();
      redacted = new Set();
    },
  };
}

// Find one labeled section of a prompt after the user edited the whole prompt,
// so later roles start from the reviewed wording. Every prompt is still shown.
export function editedSection(sent, approved, label, value) {
  if (!value || approved.includes(label + value)) return value;
  const start = sent.indexOf(label + value);
  if (start === -1) return value;
  const next = sent.slice(start + label.length + value.length).slice(0, 14);
  const from = approved.indexOf(label);
  const to = !next.trim() ? approved.length : approved.indexOf(next, from + label.length);
  if (from !== -1 && to !== -1) return approved.slice(from + label.length, to).trim() || "[Removed]";
  // The surrounding text changed too. Never bring back what the check flags.
  return approved.includes(value) ? value : suggestRedactions(value).text;
}
