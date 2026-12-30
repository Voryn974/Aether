// Offline quick entry. The selected civil day anchors every explicit relative date.
// A date on one task carries forward until the next explicit date.
import { dateOf, shift, validDay } from "./dates.js";

const weekdays = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
const months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
const weekday =
  "(?:(?:this|next|last)\\s+)?(?:sun(?:day)?|mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?)";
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
// proposing a single event on the wrong day.
const repeating = new RegExp("\\b(?:every|each)\\s+(?:(day|week)|(" + weekday + ")s?)\\b", "i");
const otherPattern = new RegExp(
  "\\b(?:every|each)\\s+(?:(?:other|second|third|few|couple|\\d{1,3}(?:st|nd|rd|th)?|two|three|four)\\s+" +
    "(?:of\\s+)?(?:" +
    weekday +
    "|day|week|month|year)s?|" +
    "(?:weekday|weekend|month|year|morning|afternoon|evening|night)s?|" +
    weekday +
    "s?\\s*(?:,|/|&|\\band\\b|\\bor\\b)\\s*(?:and\\s+|or\\s+)?" +
    weekday +
    "s?)\\b",
  "i",
);
const dayWords =
  "(?:" +
  relative +
  "|" +
  weekday +
  "|" +
  month +
  "\\s+\\d|\\d{1,2}(?:st|nd|rd|th)?\\s+" +
  month +
  "|\\d{4}-)";
const repeatEnd = new RegExp(
  "\\b(?:(?:until|till|through)\\s+(?:the\\s+)?" +
    dayWords +
    "|for\\s+(?:the\\s+next\\s+)?(?:an?|\\d{1,3}|two|three|four|five|six|seven|eight|nine|ten)\\s+(?:days?|weeks?|months?|years?|times))",
  "i",
);

function takeRepeat(text) {
  if (otherPattern.test(text))
    throw Error(
      "Quick entry repeats an event every day or on one weekday. Try “every Monday”, or use New event in Calendar.",
    );
  const match = repeating.exec(text);
  if (!match) return { text, repeat: 0 };
  if (repeatEnd.test(text))
    throw Error("Leave out when the repeat ends. You can set the number of occurrences next.");
  // “This Monday” includes today when the selected day is a Monday.
  const first = match[2] ? "this " + match[2] : "";
  const rest = text.slice(0, match.index) + first + text.slice(match.index + match[0].length);
  return {
    text: rest.replace(/\b(?:starting|beginning)(?:\s+(?:on|from))?\s+/i, "").trim(),
    repeat: match[1]?.toLowerCase() === "day" ? 1 : 7,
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
  const target = weekdays.findIndex((name) => name.startsWith(words.at(-1)));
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
    if (!weekdays[dateOf(day).getDay()].startsWith(week[0].toLowerCase().split(" ").at(-1)))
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

function parseTask(text, base, previous) {
  const task = text.replace(/^(?:please )?(?:schedule|add|remind me to|event:|task:)\s+/i, "");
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
  repeating.test(text) ||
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

export function parseEvents(text, base) {
  const normalized = normalize(text);
  // Check before splitting, so “every Monday and Friday” stays in one piece.
  takeRepeat(normalized);
  const clauses = normalized.split(/\s*;\s*|,?\s+(?:and )?then\s+|,\s+and\s+/i);
  const tasks = [];
  for (const clause of clauses) {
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
  }
  const result = [];
  let day = base;
  for (const task of tasks.filter(Boolean)) {
    const item = parseTask(task, base, day);
    result.push(item);
    // The first date of a repeat says nothing about the tasks that follow it.
    if (!item.repeat) day = item.day;
  }
  if (!result.length) throw Error("Enter at least one calendar task.");
  return result;
}
