// Choose the earlier turns a model may receive again. A cloud model only gets
// its own completed replies, paired with the text the user approved for it.
const maxTurns = 6;
export const contextLimit = 40000;
// The backend accepts up to this many characters in each message of local history.
const localMessage = 32768;

export function earlierMessages(turns, target, { cloud = false, limit = contextLimit } = {}) {
  const items = [];
  let remaining = limit;
  for (const turn of turns.slice(-maxTurns).reverse()) {
    const answer = turn.answers.find(
      (x) => x.target.provider === target.provider && x.target.identity === target.identity && x.text,
    );
    if (!answer) continue;
    // The visible question can hold details removed during the cloud review.
    // Without a record of what was approved, leave the whole turn out.
    const question = cloud ? answer.approved : turn.prompt;
    if (!question) continue;
    remaining -= question.length + answer.text.length;
    if (remaining < 0) break;
    if (!cloud && Math.max(question.length, answer.text.length) > localMessage) break;
    items.unshift({ role: "user", content: question }, { role: "assistant", content: answer.text });
  }
  return items;
}

// An unchanged prompt repeats only the message. One-time references and custom
// instructions belong to the request they were reviewed with. After an edit,
// the approved copy is the only version known to be safe to send again.
export function approvedQuestion(message, reviewed, approved) {
  return approved === reviewed.trim() ? message : approved;
}
