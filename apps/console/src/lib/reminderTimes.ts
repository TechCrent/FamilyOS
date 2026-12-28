/** When a reminder comes, as whole minutes before. The server's words and usual times are in notifications/lead.py. */
export const USUAL = [1440, 120, 10, 0];
export const USUAL_DAYS = [1440, 0];
export const MOST = 5;
const TIMED = [10080, 2880, 1440, 180, 120, 60, 30, 15, 10, 0];
const DATED = [10080, 2880, 1440, 0];

function span(m: number): string {
  const [size, word] = m % 10080 === 0 ? [10080, "week"] : m % 1440 === 0 ? [1440, "day"] : m % 60 === 0 ? [60, "hour"] : [1, "minute"];
  return `${m / Number(size)} ${word}${m === size ? "" : "s"}`;
}

/** `dated`: it has only a date, so it comes in the morning. */
export function beforeLabel(m: number, dated = false): string {
  if (m === 0) return dated ? "That morning" : "At the time";
  return `${span(m)} before`;
}

/** The choices offered, with any already chosen that isn't one of them. */
export function choices(chosen: number[], dated = false): number[] {
  return [...new Set([...(dated ? DATED : TIMED), ...chosen])].sort((a, b) => b - a);
}

export function toggled(chosen: number[], m: number): number[] {
  return chosen.includes(m) ? chosen.filter((x) => x !== m) : [...chosen, m].sort((a, b) => b - a);
}

export function said(chosen: number[], dated = false): string {
  const words = [...chosen].sort((a, b) => b - a).map((m, i) => (i ? beforeLabel(m, dated).toLowerCase() : beforeLabel(m, dated)));
  return words.length ? words.join(", ") : "None";
}
