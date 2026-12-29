// Local suggestions for text the user is already reviewing. Bounded inputs,
// literal placeholders, no storage, dictionary downloads or network access.
const patterns = [
  [
    "Credential",
    /\b(?:authorization[ \t]*[:=][ \t]*(?:bearer|basic)|bearer)[ \t]+[a-z0-9._~+/=-]{6,}/gi,
  ],
  [
    "Credential",
    /(\b(?:api[_ -]?key|access[_ -]?token|password|secret|token)["']?[ \t]*[:=][ \t]*)("(?:[^"\\\r\n]|\\.)*"|'(?:[^'\\\r\n]|\\.)*'|[^\s,;&]+)/gi,
    null,
    (_, label, secret) => {
      const quote = /["']/.test(secret[0]) ? secret[0] : "";
      return label + quote + "[Credential]" + quote;
    },
  ],
  ["Credential", /\b(?:sk-(?:ant-)?|AIza|gh[pousr]_|github_pat_|xox[baprs]-)[A-Za-z0-9_.-]{12,}/g],
  ["Email", /(?<![\w.+%-])[\w.+%-]{1,128}@[a-z\d.-]{1,253}\.[a-z]{2,63}\b/gi],
  ["ID", /(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)/g],
  ["IP address", /\b(?:\d{1,3}\.){3}\d{1,3}\b/g, (value) => value.split(".").every((n) => +n <= 255)],
  ["Card number", /(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)/g],
  [
    "Phone",
    /(?<![\w.])(?:\+\d{1,3}[ .-]?)?(?:\(\d{2,4}\)[ .-]?)?(?:\d[ .-]?){6,14}\d(?!\w|\.\d)/g,
    (value) => {
      const digits = value.replace(/\D/g, "").length;
      return digits >= 10 && digits <= 15 && !/^\d{4}-\d{2}-\d{2}\b/.test(value);
    },
  ],
];

export function suggestRedactions(text) {
  if (typeof text !== "string" || text.length > 32768)
    throw Error("Review up to 32,768 characters at a time.");
  const counts = {};
  for (const [name, pattern, accept, render] of patterns) {
    text = text.replace(pattern, (value, ...groups) => {
      if (accept && !accept(value)) return value;
      counts[name] = (counts[name] || 0) + 1;
      return render ? render(value, ...groups) : "[" + name + "]";
    });
  }
  return { text, counts };
}
