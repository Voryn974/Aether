// Input allowances and labels for downloaded chat models. The backend owns the limits.

// Aether requests at most a quarter of the context for the answer, so every
// supported combination leaves room for this many characters.
const minimum = 6000;

// Members carry their own allowance. The Assistant's target uses the running model.
export function promptLimit(target, running = null) {
  if (target?.provider !== "llama") return 32768;
  return target.promptLimit || running?.limits?.prompt || minimum;
}

// Keep earlier turns within the space left by the prompt, with room for a longer follow-up.
export function historyRoom(limits, length) {
  const room = limits?.characters || minimum;
  return room - Math.max(2200, length);
}

export function limitLabel({ context, answer }) {
  return context.toLocaleString() + " context · " + answer.toLocaleString() + " answer tokens";
}

// Keep a longer answer selected when a new context still supports it.
export function answerFor(choice, wanted) {
  return choice.answers.filter((n) => n <= wanted).at(-1) || choice.answers[0];
}
