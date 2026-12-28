/**
 * Typed dates: people type DD/MM/YYYY, the server
 * gets YYYY-MM-DD. Typing is checked as it happens, so a wrong date is caught before saving.
 */

export const FIRST_YEAR = 1900;
/** People's dates (birth, death) may reach back to ancestors born long before 1900. */
export const PEOPLE_FIRST_YEAR = 1000;
/** The last year a date may fall in: ten years ahead. */
export function lastYear(now: Date = new Date()) {
  return now.getFullYear() + 10;
}

export const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

const pad = (n: number) => String(n).padStart(2, "0");

export function daysInMonth(year: number, month: number) {
  return new Date(year, month, 0).getDate();
}

/** Digits only, with the slashes put in as you type: "2503" → "25/03". */
export function maskDate(typed: string): string {
  // Someone typed their own slashes ("1/3/2026"): pad the day and month they finished.
  const parts = typed.replace(/[^\d/]/g, "").split("/");
  if (parts.length > 1) {
    typed = parts.map((x, i) => (i < 2 && i < parts.length - 1 && x.length === 1 ? `0${x}` : x)).join("");
  }
  const digits = typed.replace(/\D/g, "").slice(0, 8);
  if (digits.length <= 2) return digits;
  if (digits.length <= 4) return `${digits.slice(0, 2)}/${digits.slice(2)}`;
  return `${digits.slice(0, 2)}/${digits.slice(2, 4)}/${digits.slice(4)}`;
}

/** "2026-03-25" → "25/03/2026"; anything else is returned as it is. */
export function isoToDisplay(iso: string): string {
  if (!ISO_DATE.test(iso)) return iso;
  const [y, m, d] = iso.split("-");
  return `${d}/${m}/${y}`;
}

export type DateCheck = { iso: string | null; error: string | null };

/**
 * Checks a DD/MM/YYYY entry. Empty is fine (the form decides whether a date is needed).
 * `min`/`max` (YYYY-MM-DD) narrow the range further, e.g. no future dates for money spent.
 */
export function checkDate(text: string, opts: { now?: Date; min?: string; max?: string; firstYear?: number } = {}): DateCheck {
  const first = opts.firstYear ?? FIRST_YEAR;
  const t = text.trim();
  if (!t) return { iso: null, error: null };
  if (/[^\d/]/.test(t)) return { iso: null, error: "Use numbers only: day/month/year." };
  const m = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(t);
  if (!m) return { iso: null, error: "Write the whole date: day/month/year, e.g. 25/03/2026." };
  const [day, month, year] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const top = lastYear(opts.now);
  if (month < 1 || month > 12) return { iso: null, error: "The month runs from 01 to 12." };
  if (year < first || year > top) return { iso: null, error: `The year must be between ${first} and ${top}.` };
  const days = daysInMonth(year, month);
  if (day < 1 || day > days) return { iso: null, error: `That month has ${days} days.` };
  const iso = `${year}-${pad(month)}-${pad(day)}`;
  if (opts.min && iso < opts.min) return { iso: null, error: `It can't be before ${isoToDisplay(opts.min)}.` };
  if (opts.max && iso > opts.max) return { iso: null, error: `It can't be after ${isoToDisplay(opts.max)}.` };
  return { iso, error: null };
}
