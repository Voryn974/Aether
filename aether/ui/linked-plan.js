// Supported local editors only. Never infer a destination from model output.
const choices = [
  [
    "chat",
    "Assistant · New chat",
    "Create chat draft",
    32768,
    "Your current draft and any file stay in their chat. The new chat starts with just this text.",
  ],
  [
    "committee",
    "Committee · Question",
    "Open committee draft",
    32768,
    "Your model choices stay in Committee. Review the question there before asking any models.",
  ],
  [
    "inbox",
    "Inbox · New email",
    "Create email draft",
    32768,
    "Creates an unsent draft with no recipients or attachments. Other drafts stay in Inbox.",
  ],
  [
    "vault",
    "Obsidian · New note",
    "Review note",
    65536,
    "Review the note next. You choose a new Markdown file before anything is written.",
  ],
  [
    "market",
    "Market desk · Research",
    "Open research draft",
    1400,
    "Opens the research team. Review the question and team before running a round.",
  ],
  [
    "image",
    "Create studio · Image prompt",
    "Open image draft",
    32768,
    "Keeps existing Studio settings, including any reference image. Check them before rendering.",
  ],
  [
    "speech",
    "Create studio · Speech script",
    "Open speech draft",
    4000,
    "Keeps your speech settings. You can edit the script again before generating audio.",
  ],
  [
    "calendar",
    "Calendar · Task or event",
    "Review event",
    2000,
    "Review the title, date and notes next. Add a start time for an event or leave it blank for a task.",
  ],
];

export function destinations(origin, full) {
  return choices
    .filter(([id]) => id !== origin && (id !== "calendar" || full))
    .map(([id, label, action, limit, info]) => ({ id, label, action, limit, info }));
}

export function draftPlan(target, saved, edit, { replace, confirmed, disclosure = "" }) {
  const limit = Math.min(target.limit, saved.limit ?? target.limit);
  const previous = saved.text || "";
  const replacing = !!previous && !!replace;
  const incoming = disclosure ? disclosure + "\n\n" + edit : edit;
  const text = previous && !replacing ? previous + "\n\n" + incoming : incoming;
  let error = "";
  if (saved.busy) error = "Wait for the active job to finish, then choose this destination again.";
  else if (saved.blocked) error = saved.blocked;
  else if (!edit.trim()) error = "Enter some text to continue.";
  else if (text.length > limit)
    error = "Shorten the draft by " + (text.length - limit).toLocaleString() + " characters.";
  else if (replacing && !confirmed) error = "Confirm replacement to continue.";
  const action = replacing ? "Replace draft" : previous ? "Append to draft" : target.action;
  return { action, text, limit, replacing, error };
}

// Update only a freshly opened, unchanged editor. These handlers update
// in-memory draft state synchronously and never submit the form.
export function fillDraft(editor, expected, text) {
  if (
    !editor?.isConnected ||
    typeof editor.oninput !== "function" ||
    editor.disabled ||
    editor.readOnly ||
    editor.closest("[hidden]")
  )
    throw Error("The destination isn't ready. Your draft was kept.");
  if (editor.value !== expected) throw Error("The destination changed. Review it again.");
  if (text.length > editor.maxLength || !text.trim())
    throw Error("Check the draft length and try again.");
  try {
    editor.value = text;
    editor.oninput();
    if (editor.value !== text) throw Error();
  } catch {
    editor.value = expected;
    try {
      editor.oninput();
    } finally {
      editor.value = expected;
    }
    throw Error("Could not update the destination. Your original draft was kept.");
  }
}
