/** A time of day as a digital clock shows it, and as the apps keep it: HH:MM in 24-hour time. */

const two = (n: number) => String(n).padStart(2, "0");
export const TIME = /^([01]\d|2[0-3]):([0-5]\d)$/;

/** 12 first, as on a clock: 12:00 AM is midnight and 12:00 PM is noon. */
export const HOURS = ["12", ...Array.from({ length: 11 }, (_, i) => String(i + 1))] as const;
export const MINUTES = Array.from({ length: 60 }, (_, i) => two(i));
export const AM_PM = ["AM", "PM"] as const;

/** Places in the three lists above. */
export type Clock = { hour: number; minute: number; half: number };

/** With no time yet, the current hour. */
export function toClock(value: string, now: Date = new Date()): Clock {
  const m = TIME.exec(value.trim());
  const [h, minute] = m ? [Number(m[1]), Number(m[2])] : [now.getHours(), 0];
  return { hour: h % 12, minute, half: h < 12 ? 0 : 1 };
}

export function fromClock({ hour, minute, half }: Clock): string {
  return `${two(hour + half * 12)}:${two(minute)}`;
}

/** Digits only, with the colon put in as you type: "1930" becomes 19:30. A colon you type yourself is kept: "7:30" becomes 07:30. */
export function maskTime(typed: string): string {
  const own = /^(\d{1,2}):(\d{0,2})$/.exec(typed.replace(/[^\d:]/g, ""));
  if (own && own[1].length === 1) return `0${own[1]}:${own[2]}`;
  const digits = typed.replace(/\D/g, "").slice(0, 4);
  return digits.length > 2 ? `${digits.slice(0, 2)}:${digits.slice(2)}` : digits;
}
