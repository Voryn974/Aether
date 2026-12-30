// Offline quick entry. The selected civil day anchors every explicit relative date.
// A date on one task carries forward until the next explicit date.
import { dateOf, iso, reminderLeads, shift, validDay } from "./dates.js";

const weekdays = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
const months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
const weekday =
  "(?:(?:this|next|last)\\s+)?(?:sun(?:day)?|mon(?:day)?|tue(?:s(?:day)?)?|wed(?:s|nesday)?|thu(?:rs?(?:day)?)?|fri(?:day)?|sat(?:urday)?)";
const month =
  "(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\\.?";
const relative = "(?:the )?day after tomorrow|tomorrow|today|yesterday|in \\d{1,3} days?";
const monthDate = new RegExp(
  "\\b(?:(\\d{1,2})(?:st|nd|rd|th)?\\s+(" +
    month +
    ")|(" +
    month +
    ")\\s+(\\d{1,2})(?:st|nd|rd|th)?)(?:,?\\s+(\\d{4}))?\\b",
  "i",
);
const weekdayDate = new RegExp("\\b(" + weekday + ")\\b", "i");
const wordDate = new RegExp("\\b(" + relative + ")\\b", "i");
const isoDate = /\b\d{4}-\d{2}-\d{2}\b/;
const pad = (n) => String(n).padStart(2, "0");

// Saved repeats are daily or weekly. Refuse other patterns instead of quietly
// proposing a single event on the wrong day. A phrase in the middle of a title,
// such as "plan each week goals", is not a repeat.
const oneOf = (...words) => "(?:" + words.join("|") + ")";
const dayName = weekday.replace("(?:(?:this|next|last)\\s+)?", "");
const connectives =
  "and or at from on in for with until till through to by next this last before after during " +
  "while when if as so because about near via between around without unless due then " +
  "morning afternoon evening night lunchtime";
const phraseEnd =
  "(?=\\s*(?:$|[,;.&/+]|\\d|" +
  oneOf(...connectives.split(" ")) +
  "\\b|" +
  oneOf(
    "starting",
    "beginning",
    "except",
    "excluding",
    "but",
    "noon",
    "midnight",
    "to(?:day|night|morrow)",
  ) +
  "\\b))";
const ordinal =
  oneOf("other", "alternate", "first", "second", "third", "fourth", "fifth", "last", "next", "few") +
  "|couple(?:\\s+of)?|\\d{1,3}(?:st|nd|rd|th)?|two|three|four|five|six|seven|eight|nine|ten|twelve";
const reminding = /^(?:please\s+)?remind me\b/i;
export const wantsReminder = (text) => reminding.test(text.trim());
const leading = "^(?:please\\s+)?(?:(?:schedule|add|remind me to|event:|task:)\\s+)?";
const atStart = (body) => new RegExp(leading + "(?:every|each)\\s+(?:" + body + ")\\b", "i");
const supported = "(day|week)|(" + dayName + ")s?";
const unsupported = oneOf(
  "(?:" + ordinal + ")\\s+(?:" + dayName + "|day|week|month|year|hour|minute)s?",
  "(?:weekday|weekend|fortnight|month|quarter|year|hour|minute|morning|afternoon|evening|night)s?",
  month,
);
const repeatAtStart = atStart(supported);
const repeating = new RegExp("\\b(?:every|each)\\s+(?:" + supported + ")\\b" + phraseEnd, "i");
const otherAtStart = atStart(unsupported);
const otherPattern = new RegExp("\\b(?:every|each)\\s+" + unsupported + "(?!\\w)" + phraseEnd, "i");
const severalDays = new RegExp(
  "\\b(?:every|each)\\s+" +
    dayName +
    "s?\\s*(?:,|/|&|\\band\\b|\\bor\\b)\\s*(?:(?:and|or)\\s+)?" +
    dayName +
    "s?\\b",
  "i",
);
// A weekday always sets the date, so an unread “every Monday” would lose its day.
const everyWeekday = new RegExp("\\b(?:every|each)\\s+" + dayName + "s?\\b", "i");
const exception = /^\s*(?:except|excluding|but|unless)\b/i;
// “Every Monday next week” or “every week by Friday” names a second date.
const secondDate = new RegExp(
  "^\\s*(?:(?:(?:in|on|during|by|before|after)\\s+)?(?:the\\s+)?(?:next|this|last)\\s+" +
    oneOf("week", "month", "year", "weekend", "quarter") +
    "|(?:by|before|after|due(?:\\s+(?:on|by))?)\\s+(?:the\\s+)?" +
    oneOf(relative, weekday, month) +
    ")\\b",
  "i",
);
const endDate = new RegExp(
  "\\b(?:until|till|through)\\s+(?:the\\s+)?" +
    oneOf(relative, weekday, month + "\\s+\\d", "\\d{1,2}(?:st|nd|rd|th)?\\s+" + month, "\\d{4}-"),
  "i",
);
const endAfter = /\b(?:until|till|through)\s+(?!\d|noon\b|midnight\b)/i;
const endCount =
  /\bfor\s+(?:the\s+rest\b|(?:the\s+)?(?:next\s+)?(?:[\w-]+\s+)?(?:days?|weeks?|months?|years?|times)\b)/i;

function findRepeat(text) {
  const start = repeatAtStart.exec(text);
  if (start) return { match: start, start: start[0].search(/\b(?:every|each)\s/i) };
  const match = repeating.exec(text);
  return match && { match, start: match.index };
}
function takeRepeat(text) {
  const found = findRepeat(text);
  const after = found ? text.slice(found.match.index + found.match[0].length) : "";
  if (
    otherAtStart.test(text) ||
    otherPattern.test(text) ||
    severalDays.test(text) ||
    exception.test(after) ||
    secondDate.test(after) ||
    (!found && everyWeekday.test(text))
  )
    throw Error(
      "Quick entry repeats an event every day or on one weekday. Try “every Monday”, or use New event in Calendar.",
    );
  if (!found) return { text, repeat: 0 };
  if (endDate.test(text) || endAfter.test(after) || endCount.test(text))
    throw Error("Leave out when the repeat ends. You can set the number of occurrences next.");
  const [, period, name] = found.match;
  // “This Monday” includes today when the selected day is a Monday.
  const first = name ? "this " + name : "";
  return {
    text: (text.slice(0, found.start) + first + after)
      .replace(/\b(?:starting|beginning)(?:\s+(?:on|from))?\s+/i, "")
      .trim(),
    repeat: period?.toLowerCase() === "day" ? 1 : 7,
  };
}

function relativeDay(match, base) {
  const value = match[0].toLowerCase();
  if (value.includes("after")) return shift(base, 2);
  if (value === "tomorrow") return shift(base, 1);
  if (value === "today") return base;
  if (value === "yesterday") return shift(base, -1);
  return shift(base, Number(value.split(" ")[1]));
}

// Keep this conservative when checking a model draft. Multiple references
// could be separate tasks, so never override the proposed date in that case.
export function relativeDate(text, base) {
  const matches = [...text.matchAll(new RegExp(wordDate.source, "ig"))];
  if (matches.length !== 1 || isoDate.test(text) || monthDate.test(text) || weekdayDate.test(text))
    return "";
  return relativeDay(matches[0], base);
}

function namedDay(match, base) {
  const monthNumber = months.indexOf((match[2] || match[3]).slice(0, 3).toLowerCase()) + 1;
  const dayNumber = Number(match[1] || match[4]);
  const year = Number(match[5] || base.slice(0, 4));
  // No year means the next valid diary date, including leap years.
  const endYear = match[5] ? year : year + 8;
  for (let y = year; y <= endYear; y++) {
    const result = String(y).padStart(4, "0") + "-" + pad(monthNumber) + "-" + pad(dayNumber);
    if (validDay(result) && (match[5] || result >= base)) return result;
  }
  throw Error("Check the calendar date. Use a date like March 15 or 2030-03-15.");
}

function weekdayDay(match, base) {
  const words = match[0].toLowerCase().split(" ");
  const target = weekdays.findIndex((name) => name.startsWith(words.at(-1).slice(0, 3)));
  const delta = (target - dateOf(base).getDay() + 7) % 7;
  if (words[0] === "last") return shift(base, delta - 7);
  return shift(base, words[0] === "this" ? delta : delta || 7);
}

function takeDate(text, base, fallback) {
  if (/\b(?:on \d{1,2}\/\d{1,2}|\d{1,2}\/\d{1,2}\/\d{2,4})\b/i.test(text))
    throw Error("Use a month name or YYYY-MM-DD for the date to avoid mixing up the month and day.");
  const exact = isoDate.exec(text);
  const named = monthDate.exec(text);
  const word = wordDate.exec(text);
  const week = weekdayDate.exec(text);
  const match = exact || named || word || week;
  if (!match) return { text, day: fallback };
  const day = exact
    ? exact[0]
    : named
      ? namedDay(named, base)
      : word
        ? relativeDay(word, base)
        : weekdayDay(week, base);
  if (!validDay(day)) throw Error("Choose a valid calendar date in YYYY-MM-DD format.");
  let before = text.slice(0, match.index).trimEnd();
  const after = text.slice(match.index + match[0].length);
  if (
    week &&
    (exact || named) &&
    week.index < match.index &&
    /^[,\s]*$/.test(before.slice(week.index + week[0].length))
  ) {
    if (!weekdays[dateOf(day).getDay()].startsWith(week[0].toLowerCase().split(" ").at(-1).slice(0, 3)))
      throw Error("The weekday and calendar date do not match. Check the date and try again.");
    before = before.slice(0, week.index).trimEnd();
  }
  const rest = before.replace(/\bon$/i, "") + " " + after;
  if (isoDate.test(rest) || monthDate.test(rest) || wordDate.test(rest) || weekdayDate.test(rest))
    throw Error("Use a semicolon between tasks that have different dates.");
  return { day, text: rest };
}

const clockPart = "(?:noon|midnight|\\d{1,2}(?::\\d{1,2})?(?:\\s*(?:am|pm))?)";
const clockRange = new RegExp(
  "\\b(?:(at|from)\\s+)?(" +
    clockPart +
    ")\\b(?:\\s*(?:[-–—]|to\\b|until\\b)\\s*(" +
    clockPart +
    ")\\b)?",
  "gi",
);

function clockMinutes(token) {
  const value = token.toLowerCase();
  if (value === "noon") return 12 * 60;
  if (value === "midnight") return 0;
  const [, hours, minutes = "00", meridiem] = /^(\d{1,2})(?::(\d{1,2}))?\s*(am|pm)?$/.exec(value);
  const hour = Number(hours);
  if (
    minutes.length !== 2 ||
    Number(minutes) > 59 ||
    hour > 23 ||
    (meridiem && !(hour >= 1 && hour <= 12))
  )
    throw Error("Check the time. Try 9am or 14:30.");
  const h = meridiem ? (hour % 12) + (meridiem === "pm" ? 12 : 0) : hour;
  return h * 60 + Number(minutes);
}

const asClock = (minutes) => pad(Math.floor(minutes / 60)) + ":" + pad(minutes % 60);
const canInferPeriod = (token) => /^(?:[1-9]|1[0-2])(?::\d{2})?$/.test(token);
const isTwelveHour = (token) => /am|pm|noon|midnight/i.test(token);
function takeTime(text) {
  let time = "",
    end = "";
  const evening = /\b(?:tonight|(?:this|in the) (?:afternoon|evening))\b/i;
  const title = text.replace(clockRange, (all, prefix, start, finish) => {
    // Bare numbers can be part of a title, such as "Buy 2 tickets".
    if (!prefix && !/[a-z:]/i.test(start + (finish || ""))) return all;
    if (time) throw Error("Use a semicolon between tasks with different start times.");
    let first = clockMinutes(start);
    if (canInferPeriod(start) && evening.test(text)) first = (first % 720) + 720;
    if (finish) {
      let last = clockMinutes(finish);
      // Infer a missing AM/PM from an explicit endpoint.
      // In "11–1pm" the closest valid start is 11am. In "3–5pm" it is 3pm.
      if (canInferPeriod(start) && isTwelveHour(finish)) {
        first %= 720;
        if (first + 720 < last) first += 720;
      }
      if (canInferPeriod(finish) && (isTwelveHour(start) || evening.test(text))) {
        last %= 720;
        if (last <= first) last += 720;
      }
      if (last <= first) throw Error("Choose an end after the start on the same day. Check am and pm.");
      end = asClock(last);
    }
    time = asClock(first);
    return " ";
  });
  return { text: time ? title.replace(evening, " ") : title, time, end };
}

// “Remind me at 5pm to call” names the time first. Move it behind the task, but only
// when nothing except a time or date comes before “to”.
function taskFirst(text, base) {
  const match = /^((?:please\s+)?remind me)\s+(?!to\b)(.+?)\s+to\s+(.+)$/i.exec(text);
  if (!match) return text;
  try {
    const { text: rest } = takeDate(takeRepeat(match[2]).text, base, base);
    if (/[^\s,]/.test(takeTime(rest).text)) return text;
  } catch {
    return text; // The same words are read again below, with their own message.
  }
  return match[1] + " to " + match[3] + " " + match[2];
}

const numbers = {
  a: 1, an: 1, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9,
  ten: 10, eleven: 11, twelve: 12, fifteen: 15, twenty: 20, thirty: 30, forty: 40, "forty-five": 45,
  "forty five": 45, fifty: 50, sixty: 60, ninety: 90,
};
const amount =
  "(?:\\d{1,4}(?:\\.\\d+)?|" + Object.keys(numbers).sort((a, b) => b.length - a.length).join("|") + ")";
const hourUnit = "(?:hours?|hrs?|h)\\b";
const minuteUnit = "(?:minutes?|mins?)\\b";
const span =
  "(?:(half)\\s+an?\\s+hour\\b|(" + amount + ")(\\s+and\\s+a\\s+half)?\\s*" + hourUnit +
  "(?:(\\s+and\\s+a\\s+half\\b)|(?:\\s+and)?\\s+(" + amount + ")\\s*" + minuteUnit + ")?" +
  "|(" + amount + ")\\s*" + minuteUnit + "|(" + amount + "|the)\\s+days?\\b)";
const count = (word) => numbers[word.toLowerCase()] ?? Number(word);
function spanMinutes([, half, hours, halfBefore, halfAfter, extra, minutes, days]) {
  if (half) return 30;
  if (days) return (/^the$/i.test(days) ? 1 : count(days)) * 1440;
  if (minutes) return count(minutes);
  return (count(hours) + (halfBefore || halfAfter ? 0.5 : 0)) * 60 + (extra ? count(extra) : 0);
}
// “10 minutes before my 3pm meeting” asks for an early alert, not a 3pm one.
const early = new RegExp("^((?:please\\s+)?remind me)\\s+" + span + "\\s+before\\s+", "i");
const anyEarly = new RegExp(
  "\\b(?:minutes?|mins?|hours?|hrs?|days?|weeks?)\\s+(?:before|early|earlier|ahead|prior|beforehand)\\b",
  "i",
);
function takeLead(text) {
  const match = early.exec(text);
  if (!match) {
    if (anyEarly.test(text))
      throw Error("Start with how early to alert, such as “remind me 10 minutes before my 3pm meeting”.");
    return { text, lead: 0 };
  }
  const lead = spanMinutes([match[0], ...match.slice(2)]);
  if (!reminderLeads.includes(lead))
    throw Error("Reminders can alert 5, 10, 15 or 30 minutes, 1 or 2 hours, or 1 day before.");
  return { text: match[1] + " about " + text.slice(match[0].length), lead };
}
// “In 20 minutes” counts from the clock, even when another day is selected. Round
// up to the next whole minute so the time cannot pass while it is being reviewed.
const soon = new RegExp("\\bin\\s+" + span, "i");
const vagueSoon = /\bin\s+(?:[\w.-]+\s+){0,4}?(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)\b/i;
function takeSoon(text, now) {
  const match = soon.exec(text);
  // Days have no clock time. The date rules read “in 3 days”.
  const found = match && !match[7];
  const rest = found
    ? text.slice(0, match.index) + " " + text.slice(match.index + match[0].length)
    : text;
  const minutes = found ? spanMinutes(match) : 0;
  if (vagueSoon.test(rest) || (found && !(minutes >= 1)))
    throw Error("Check the time. Try “in 20 minutes” or “in 1 hour 30 minutes”.");
  if (!found) return { text };
  const at = new Date(Math.ceil((now.getTime() + minutes * 60000) / 60000) * 60000);
  return { text: rest, day: iso(at), time: pad(at.getHours()) + ":" + pad(at.getMinutes()) };
}

function parseTask(text, base, previous) {
  const task = text.replace(
    /^(?:please )?(?:schedule|add|remind me(?:\s+(?:to|about|of|that))?|event:|task:)\s+/i,
    "",
  );
  const { text: once, repeat } = takeRepeat(task);
  const dated = takeDate(once, base, repeat ? base : previous);
  const timed = takeTime(dated.text);
  const name = timed.text.replace(/\s+/g, " ").replace(/^[\s,.:]+|[\s,.]+$/g, "");
  return {
    name,
    day: dated.day,
    time: timed.time,
    end: timed.end,
    note: "",
    done: false,
    kind: "event",
    ...(repeat ? { repeat } : {}),
  };
}

function normalize(text) {
  return text
    .trim()
    .replace(/\s+/g, " ")
    .replace(/(\d)\s*([ap])\.m\./gi, "$1$2m");
}

export function parseEvent(text, base) {
  return parseTask(normalize(text), base, base);
}

const hasClock = (text) =>
  /\b(?:at|from)\s+\d|\b(?:noon|midnight|\d{1,2}:\d{2}|\d{1,2}\s*(?:am|pm))\b/i.test(text);
const hasDay = (text) =>
  !!findRepeat(text) ||
  isoDate.test(text) ||
  monthDate.test(text) ||
  wordDate.test(text) ||
  weekdayDate.test(text);
function splitAnd(text) {
  const pieces = text.split(/\s+and\s+/i);
  const result = [];
  let current = pieces.shift();
  for (const next of pieces) {
    if ((hasClock(current) || hasDay(current)) && (hasClock(next) || hasDay(next))) {
      result.push(current);
      current = next;
    } else current += " and " + next;
  }
  return [...result, current];
}

export function parseEvents(text, base, now = new Date()) {
  const normalized = normalize(text);
  const clauses = normalized.split(/\s*;\s*|,?\s+(?:and )?then\s+|,\s+and\s+/i);
  const tasks = [];
  const sharedRepeats = new Map();
  const reminders = new Map();
  let remind = false;
  for (const raw of clauses) {
    // “Remind me to” covers the tasks after it until another command starts one.
    if (wantsReminder(raw)) remind = true;
    else if (/^(?:please )?(?:schedule\b|add\b|event:|task:)/i.test(raw)) remind = false;
    const early = remind ? takeLead(raw) : { text: raw };
    const found = remind ? takeSoon(early.text, now) : { text: raw };
    if (remind) {
      found.lead = early.lead;
      found.text = taskFirst(found.text.replace(/\s+/g, " ").trim(), base);
    }
    const clause = found.text.replace(/\s+/g, " ").trim();
    // Check before splitting, so “every Monday and Friday” stays in one piece.
    // A repeat that opens a clause also covers its other tasks.
    const { repeat } = takeRepeat(clause);
    const shared = repeat && repeatAtStart.test(clause) ? repeat : 0;
    const first = tasks.length;
    // Preserve a leading date (Monday, call…) or a weekday with a month date.
    const pieces = clause.split(/,\s+(?=[a-z]|\d{1,2}(?::|\s*(?:am|pm)))/i);
    let current = pieces.shift();
    for (const next of pieces) {
      const previousDayOnly =
        hasDay(current) && !takeDate(takeRepeat(current).text, base, base).text.trim();
      const nextIsDate = monthDate.exec(next)?.index === 0 || wordDate.exec(next)?.index === 0;
      if (
        previousDayOnly ||
        (nextIsDate && !parseTask(next, base, base).name) ||
        /^(?:at|from)\s+/i.test(next)
      ) {
        current += " " + next;
      } else {
        tasks.push(...splitAnd(current));
        current = next;
      }
    }
    tasks.push(...splitAnd(current));
    if (remind) for (let i = first; i < tasks.length; i++) reminders.set(i, found);
    for (let i = first + 1; i < tasks.length; i++)
      if (shared && !hasDay(tasks[i])) sharedRepeats.set(i, shared);
  }
  const result = [];
  let day = base;
  for (const [index, task] of tasks.entries()) {
    if (!task) continue;
    const item = parseTask(task, base, day);
    if (sharedRepeats.has(index)) item.repeat = sharedRepeats.get(index);
    if (reminders.has(index)) {
      const at = reminders.get(index);
      item.remind = at.lead;
      if (at.time) {
        if (item.time || item.repeat || hasDay(task))
          throw Error("Use one time for this reminder, such as “in 20 minutes” or “at 5pm”.");
        Object.assign(item, { day: at.day, time: at.time });
      }
    }
    result.push(item);
    day = item.day;
  }
  if (result.some((item) => item.repeat) && result.some((item) => !item.name))
    throw Error(
      "Keep each title and its repeat together, such as “Gym every Monday at 6pm”. Separate events with a semicolon.",
    );
  if (!result.length) throw Error("Enter at least one calendar task.");
  return result;
}
