/** How something repeats: how often, every how many, on which days of the week, and the last day. One rule for tasks and events. */
import { formatDate } from "./format.ts";
import { ISO_DATE } from "./dates.ts";

export type Frequency = "" | "daily" | "weekly" | "monthly" | "yearly";
export type RepeatForm = { frequency: Frequency; interval: string; weekdays: number[]; until: string };
export type Repeat = { frequency: string; interval: number; weekdays?: number[]; until: string | null };
export const NO_REPEAT: RepeatForm = { frequency: "", interval: "1", weekdays: [], until: "" };
export const HOW_OFTEN: { id: Frequency; label: string }[] = [
  { id: "daily", label: "Every day" }, { id: "weekly", label: "Every week" }, { id: "monthly", label: "Every month" }, { id: "yearly", label: "Every year" },
];
/** 0 is Monday, as on the server. */
export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const UNIT: Record<string, string> = { daily: "day", weekly: "week", monthly: "month", yearly: "year" };

/** The day of the week of a date, 0 for Monday; null when it isn't one. */
export function weekdayOf(iso: string): number | null {
  if (!ISO_DATE.test(iso)) return null;
  const [y, m, d] = iso.split("-").map(Number);
  return (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7;
}

export const toggleDay = (days: number[], day: number): number[] => (days.includes(day) ? days.filter((d) => d !== day) : [...days, day].sort());

/** Choosing how often starts with the first day's own day of the week. */
export function chooseOften(v: RepeatForm, frequency: Frequency, first: string): RepeatForm {
  const day = weekdayOf(first);
  return { ...v, frequency, weekdays: frequency === "weekly" ? (v.weekdays.length || day === null ? v.weekdays : [day]) : [] };
}

/** "Every how many weeks". */
export const everyLabel = (f: Frequency) => `Every how many ${UNIT[f] || "time"}s`;

export function repeatProblem(v: RepeatForm, first: string, most = 52): string | null {
  if (!v.frequency) return null;
  const n = v.interval.trim();
  if (!/^\d{1,3}$/.test(n) || Number(n) < 1 || Number(n) > most) return `Repeat every 1 to ${most} ${UNIT[v.frequency]}s.`;
  if (v.until && !ISO_DATE.test(v.until)) return "Write the last day as day/month/year.";
  if (v.until && ISO_DATE.test(first) && v.until < first) return "The last day comes before the first.";
  return null;
}

/** What the server is sent, or undefined when it doesn't repeat. */
export function repeatBody(v: RepeatForm): { frequency: string; interval: number; weekdays: number[]; until: string | null } | undefined {
  if (!v.frequency) return undefined;
  return { frequency: v.frequency, interval: Number(v.interval), weekdays: v.frequency === "weekly" ? v.weekdays : [], until: v.until || null };
}

/** "Every 2 weeks on Mon, Wed, until 3 Mar 2027". */
export function repeatSaid(r: Repeat | null | undefined): string | null {
  if (!r || !UNIT[r.frequency]) return null;
  const every = r.interval > 1 ? `Every ${r.interval} ${UNIT[r.frequency]}s` : `Every ${UNIT[r.frequency]}`;
  const days = (r.weekdays || []).map((d) => WEEKDAYS[d]).filter(Boolean).join(", ");
  return `${every}${days ? ` on ${days}` : ""}${r.until ? `, until ${formatDate(r.until)}` : ""}`;
}
