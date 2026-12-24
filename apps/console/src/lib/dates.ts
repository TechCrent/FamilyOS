/**
 * The date range every date field accepts: from 1900
 * to ten years ahead. The browser's calendar is limited to it, and typed dates are checked.
 */
export const DATE_MIN = "1900-01-01";
/** People's dates (birth, death) may reach back to ancestors born long before 1900. */
export const PEOPLE_DATE_MIN = "1000-01-01";

export function dateMax(now: Date = new Date()) {
  return `${now.getFullYear() + 10}-12-31`;
}

/** Today as YYYY-MM-DD, in local time. */
export function today(now: Date = new Date()) {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

const display =(iso: string) => iso.split("-").reverse().join("/");

/**
 * A problem with a YYYY-MM-DD value, or null. Empty is fine (required is checked elsewhere).
 * `min` replaces the 1900 floor when given (people's dates pass PEOPLE_DATE_MIN).
 */
export function dateProblem(value: string, min?: string, max?: string, now: Date = new Date()): string | null {
  if (!value) return null;
  const lo = min || DATE_MIN;
  const hi = max && max < dateMax(now) ? max : dateMax(now);
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!m) return "Write a whole date: day/month/year.";
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const real = new Date(y, mo - 1, d);
  if (real.getFullYear() !== y || real.getMonth() !== mo - 1 || real.getDate() !== d) return "That date doesn't exist.";
  if (value < lo || value > hi) return `Choose a date between ${display(lo)} and ${display(hi)}.`;
  return null;
}
