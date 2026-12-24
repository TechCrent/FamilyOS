/**
 * Text for the voice (stage 3E). The voice reads words from its English dictionary and silently drops anything
 * else, so numbers, times, dates, money and abbreviations are written out as words first. Words still unknown
 * after this (most names) get a pronunciation guessed from their spelling on the phone (VoiceModule.kt).
 */
import { SPOKEN } from "./currencies.ts";


const ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
  "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"];
const TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"];
const SCALES: [number, string][] = [[1e12, "trillion"], [1e9, "billion"], [1e6, "million"], [1e3, "thousand"]];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
  "November", "December"];
const ORDINAL_WORDS: Record<string, string> = {
  one: "first", two: "second", three: "third", five: "fifth", eight: "eighth", nine: "ninth", twelve: "twelfth",
};

function belowHundred(n: number): string {
  if (n < 20) return ONES[n];
  const t = TENS[Math.floor(n / 10)];
  return n % 10 ? `${t}-${ONES[n % 10]}` : t;
}

function belowThousand(n: number): string {
  const h = Math.floor(n / 100);
  const rest = n % 100;
  if (!h) return belowHundred(rest);
  return rest ? `${ONES[h]} hundred and ${belowHundred(rest)}` : `${ONES[h]} hundred`;
}

/** 1500 -> "one thousand five hundred"; 2050 -> "two thousand and fifty" (British "and"). */
export function numberWords(n: number): string {
  if (!Number.isFinite(n)) return "";
  if (n < 0) return `minus ${numberWords(-n)}`;
  n = Math.floor(n);
  if (n < 1000) return belowThousand(n);
  const parts: string[] = [];
  let rest = n;
  for (const [size, name] of SCALES) {
    if (rest >= size) {
      parts.push(`${belowThousand(Math.floor(rest / size))} ${name}`);
      rest %= size;
    }
  }
  if (rest) parts.push(rest < 100 ? `and ${belowHundred(rest)}` : belowThousand(rest));
  return parts.join(" ");
}

/** "2.5" -> "two point five"; "1,500" -> "one thousand five hundred". */
function decimalWords(raw: string): string {
  const clean = raw.replace(/,/g, "");
  const [whole, frac] = clean.split(".");
  const head = numberWords(Number(whole || "0"));
  if (!frac) return head;
  return `${head} point ${[...frac].map((d) => ONES[Number(d)]).join(" ")}`;
}

/** 1 -> "first", 22 -> "twenty-second", 18 -> "eighteenth". */
export function ordinalWords(n: number): string {
  const words = numberWords(n);
  const m = /^(.*?)([a-z]+)$/.exec(words);
  if (!m) return words;
  const [, head, last] = m;
  if (ORDINAL_WORDS[last]) return head + ORDINAL_WORDS[last];
  if (last.endsWith("y")) return `${head}${last.slice(0, -1)}ieth`;
  return `${head}${last}th`;
}

/** 2026 -> "twenty twenty-six"; 2005 -> "two thousand and five"; 1990 -> "nineteen ninety". */
function yearWords(y: number): string {
  if (y >= 2000 && y < 2010) return numberWords(y);
  const hi = Math.floor(y / 100);
  const lo = y % 100;
  if (lo === 0) return `${belowHundred(hi)} hundred`;
  return `${belowHundred(hi)} ${lo < 10 ? `oh ${ONES[lo]}` : belowHundred(lo)}`;
}

/** "3:30 pm" -> "three thirty p m". A 24-hour time ("09:00", "17:30") is said the 12-hour way, as people say it. */
function timeWords(h: number, m: number, suffix?: string, twentyFour = false): string {
  if (!suffix && twentyFour) {
    if (h === 0 && m === 0) return "midnight";
    if (h === 12 && m === 0) return "midday";
    suffix = h >= 12 ? "pm" : "am";
    h = h % 12 || 12;
  }
  const ampm = suffix ? ` ${suffix.replace(/\./g, "").toLowerCase() === "am" ? "a m" : "p m"}` : "";
  if (m === 0) return suffix ? `${numberWords(h)}${ampm}` : `${numberWords(h)} o'clock`;
  const mins = m < 10 ? `oh ${ONES[m]}` : belowHundred(m);
  return `${numberWords(h)} ${mins}${ampm}`;
}

function money(amount: string, one: string, many: string, cents?: [string, string]): string {
  const clean = amount.replace(/,/g, "");
  const [whole, frac] = clean.split(".");
  const w = Number(whole || "0");
  let out = `${numberWords(w)} ${w === 1 ? one : many}`;
  const c = frac ? Number(frac.padEnd(2, "0").slice(0, 2)) : 0;
  if (c && cents) out += ` and ${numberWords(c)} ${c === 1 ? cents[0] : cents[1]}`;
  return out;
}

const SPELLED: Record<string, string> = {
  FamilyAI: "Family A I",
  OK: "okay",
  MoMo: "momo",
  ...Object.fromEntries(Object.entries(SPOKEN).map(([code, c]) => [code, c.many])),
};

const ABBREVIATIONS: [RegExp, string][] = [
  [/\be\.g\./gi, "for example"],
  [/\bi\.e\./gi, "that is"],
  [/\betc\./gi, "et cetera"],
  [/\bvs\.?(?=\s)/gi, "versus"],
  [/\bapprox\.(?=\s)/gi, "about"],
  [/\bNo\.\s?(?=\d)/g, "number "],
  [/\bMrs\.?(?=\s)/g, "Missus"],
  [/\bMr\.?(?=\s)/g, "Mister"],
  [/\bDr\.?(?=\s)/g, "Doctor"],
  [/\bSt\.?(?=\s[A-Z])/g, "Saint"],
];

/** Writes out what the voice can't read: markdown, links, money, times, dates, numbers and abbreviations. */
const DAYS: Record<string, string> = { Mon: "Monday", Tue: "Tuesday", Tues: "Tuesday", Wed: "Wednesday", Thu: "Thursday",
  Thur: "Thursday", Thurs: "Thursday", Fri: "Friday", Sat: "Saturday", Sun: "Sunday" };
const SHORT_MONTHS: Record<string, string> = { Jan: "January", Feb: "February", Mar: "March", Apr: "April", Jun: "June",
  Jul: "July", Aug: "August", Sep: "September", Sept: "September", Oct: "October", Nov: "November", Dec: "December" };
const DAY = String.raw`(Mon|Tues?|Wed|Thu(?:rs?)?|Fri|Sat|Sun)\.?`;
const MON = String.raw`(Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.?`;
// What makes a short name a date and not a word or a name ("we sat in the sun", "Jan said"): a number, a dash,
// "to", "and", "or" or a comma after it.
const DATE_NEXT = String.raw`(?=\s*(?:\d|[-\u2013\u2014]|to\b|and\b|or\b|,|:))`;

/** "Mon" -> "Monday", "Jan-Mar" -> "January to March". Mon, Tue, Thu and Fri are always days;
 * Wed, Sat and Sun, and the months, only where they read as dates. */
export function fullDayAndMonthNames(text: string): string {
  let t = text.replace(new RegExp(String.raw`\b${DAY}\s*[-\u2013\u2014]\s*${DAY}(?![A-Za-z])`, "g"), (_, a, b) => `${DAYS[a]} to ${DAYS[b]}`);
  t = t.replace(new RegExp(String.raw`\b${MON}\s*[-\u2013\u2014]\s*${MON}(?![A-Za-z])`, "g"), (_, a, b) => `${SHORT_MONTHS[a]} to ${SHORT_MONTHS[b]}`);
  t = t.replace(/\b(Mon|Tues?|Thu(?:rs?)?|Fri)\.?(?![A-Za-z])/g, (_, d) => DAYS[d]);
  t = t.replace(new RegExp(String.raw`\b(Wed|Sat|Sun)\.?${DATE_NEXT}`, "g"), (_, d) => DAYS[d]);
  return t.replace(new RegExp(String.raw`\b${MON}${DATE_NEXT}`, "g"), (_, m) => SHORT_MONTHS[m]);
}

export function speechText(input: string): string {
  let t = input;
  // Markdown and links.
  t = t.replace(/```[\s\S]*?```/g, " ").replace(/`([^`]*)`/g, "$1");
  t = t.replace(/\[([^\]]+)\]\([^)]*\)/g, "$1");
  t = t.replace(/https?:\/\/\S+/g, "a link");
  t = t.replace(/^\s{0,3}#{1,6}\s+/gm, "").replace(/^\s*(?:[-*•]|\d+[.)])\s+/gm, "").replace(/[*_~]{1,3}([^*_~]+)[*_~]{1,3}/g, "$1");
  // Each line is said as its own sentence, so list items get a pause.
  t = t.replace(/([^.!?:;,\s])[ \t]*\n+/g, "$1. ").replace(/\n+/g, " ");
  for (const [re, words] of ABBREVIATIONS) t = t.replace(re, words);
  t = fullDayAndMonthNames(t);
  // Money: GHS 250, ₵1,500.50, KSh 40, $40, 12 EUR.
  const amt = String.raw`((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)`;
  for (const [code, { signs, one, many, cents }] of Object.entries(SPOKEN)) {
    const before = [code, ...signs].map((x) => (/^[A-Z]/i.test(x) ? "\\b" : "") + x.replace("$", "\\$")).join("|");
    t = t.replace(new RegExp(String.raw`(?:${before})\s?${amt}`, "g"), (_, a) => money(a, one, many, cents));
    t = t.replace(new RegExp(String.raw`${amt}\s?(?:${code}|${many}|${one})\b`, "g"), (_, a) => money(a, one, many, cents));
  }
  t = t.replace(new RegExp(String.raw`${amt}\s?%`, "g"), (_, a) => `${decimalWords(a)} percent`);
  // Dates: 2026-12-18 and 18/12/2026 (day first).
  t = t.replace(/\b(\d{4})-(\d{1,2})-(\d{1,2})\b/g, (all, y, m, d) =>
    Number(m) >= 1 && Number(m) <= 12 ? `the ${ordinalWords(Number(d))} of ${MONTHS[Number(m) - 1]} ${yearWords(Number(y))}` : all);
  t = t.replace(/\b(\d{1,2})\/(\d{1,2})\/(\d{4})\b/g, (all, d, m, y) =>
    Number(m) >= 1 && Number(m) <= 12 ? `the ${ordinalWords(Number(d))} of ${MONTHS[Number(m) - 1]} ${yearWords(Number(y))}` : all);
  // Times: 3:30 pm, 15:00, 9am.
  t = t.replace(/\b(\d{1,2}):(\d{2})\s?([ap]\.m\.|[ap]m\b)?(?![\w])/gi, (_, h, m, s) => timeWords(Number(h), Number(m), s, h.length === 2 || Number(h) > 12));
  t = t.replace(/\b(\d{1,2})\s?([ap]\.m\.|[ap]m\b)(?![\w])/gi, (_, h, s) => timeWords(Number(h), 0, s));
  // "18 December" -> "the eighteenth of December"; "December 18" -> "December the eighteenth".
  // "Dec. 20": the abbreviation's full stop goes; a full stop after a whole month name ends a sentence, and stays.
  t = t.replace(/\b(Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.(?=\s+\d)/g, "$1");
  const month = String.raw`(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\b`;
  const full = (m: string) => MONTHS.find((x) => x.toLowerCase().startsWith(m.toLowerCase().slice(0, 3))) || m;
  // "1-8 Nov" and "2 to 8 Nov" -> "the first to the eighth of November".
  t = t.replace(new RegExp(String.raw`\b(\d{1,2})\s*(?:[-\u2013\u2014]|to)\s*(\d{1,2})\s+${month}`, "g"),
    (_, a, b, m) => `the ${ordinalWords(Number(a))} to the ${ordinalWords(Number(b))} of ${full(m)}`);
  t = t.replace(/(\d)\s*[\u2013\u2014]\s*(?=\d)/g, "$1 to ");
  t = t.replace(/(\d)\s?(KB|MB|GB|TB)\b/g, (_, n, u) => `${n} ${{ KB: "kilobytes", MB: "megabytes", GB: "gigabytes", TB: "terabytes" }[u as "KB"]}`);
  t = t.replace(new RegExp(String.raw`\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?${month}`, "g"), (_, d, m) => `the ${ordinalWords(Number(d))} of ${full(m)}`);
  t = t.replace(new RegExp(String.raw`${month}\s+(\d{1,2})(?:st|nd|rd|th)?\b(?!:)`, "g"), (_, m, d) => `${full(m)} the ${ordinalWords(Number(d))}`);
  // Years after a month: "December 2026".
  t = t.replace(new RegExp(String.raw`(${MONTHS.join("|")})\s+((?:19|20)\d{2})\b`, "g"), (_, m, y) => `${m} ${yearWords(Number(y))}`);
  // Years after "in", "since" and the like: "in 2026" -> "in twenty twenty-six".
  t = t.replace(/\b(in|since|from|until|till|year|by|date was|year was)\s+((?:19|20)\d{2})\b(?![.,]\d)/gi, (_, w, y) => `${w} ${yearWords(Number(y))}`);
  // Ordinals: 2nd, 21st.
  t = t.replace(/\b(\d+)(st|nd|rd|th)\b/gi, (_, n) => ordinalWords(Number(n)));
  // Other words the voice can't read.
  t = t.replace(/\b[A-Za-z]+[A-Z][A-Za-z]*\b|\bOK\b|\bGHS\b/g, (w) => SPELLED[w] ?? w);
  t = t.replace(/&/g, " and ").replace(/\s\+\s/g, " plus ").replace(/(\w)\/(\w)/g, "$1 or $2");
  // Letters stuck to numbers: "4B" -> "4 B", "B4" -> "B 4".
  t = t.replace(/(\d)([A-Za-z])/g, "$1 $2").replace(/([A-Za-z])(\d)/g, "$1 $2");
  // The voice only splits words at spaces and , . ! ? ; : so brackets, quotes and dashes would hide a word.
  t = t.replace(/[’‘`´]/g, "'").replace(/[“”"«»]/g, "");
  t = t.replace(/\s*[—–]\s*|\s+-\s+/g, ", ").replace(/[()[\]{}]/g, ", ").replace(/(^|\s)'|'(?=\s|$|[,.!?;:])/g, "$1");
  t = t.replace(/\s*,(\s*,)+/g, ",").replace(/,\s*([.!?;:])/g, "$1").replace(/^\s*,\s*/, "");
  // Plain numbers.
  t = t.replace(/-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?/g, (n) => (n.startsWith("-") ? `minus ${decimalWords(n.slice(1))}` : decimalWords(n)));
  // Capitals in a row, as in "GHS" or "SMS", are read letter by letter.
  t = t.replace(/\b[A-Z]{2,5}\b/g, (w) => SPELLED[w] ?? w.split("").join(" "));
  // camelCase or two capitals inside a word: "FamilyAI" handled above; others split, e.g. "WhatsApp".
  t = t.replace(/([a-z])([A-Z])/g, "$1 $2");
  return t.replace(/\s+/g, " ").replace(/\s+([,.!?;:])/g, "$1").trim();
}
