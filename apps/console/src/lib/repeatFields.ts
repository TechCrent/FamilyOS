/**
 * "How it repeats": one set of form fields and one plain line, shared by tasks and events.
 * The fields are: how often, every how many (1 = every time), days of the week (weekly only) and the last day
 * (blank = for good). With `optional`, there is also a "Doesn't repeat" choice and the rest appears only after a pick.
 */
import { createElement } from "react";
import type { FieldSpec, FormValues } from "@/components/ui/FormDialog";
import { formatDate } from "./format.ts";

export const REPEAT_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const REPEAT_FREQUENCIES = [{ value: "daily", label: "Daily" }, { value: "weekly", label: "Weekly" }, { value: "monthly", label: "Monthly" }, { value: "yearly", label: "Yearly" }];
const UNIT: Record<string, string> = { daily: "day", weekly: "week", monthly: "month", yearly: "year" };

export type RepeatBody = { frequency: string; interval: number; weekdays: number[]; until: string | null };

/** Highest "every how many": tasks 52, events 99. */
export const TASK_MAX_EVERY = 52;
export const EVENT_MAX_EVERY = 99;

const daysOf = (value: unknown) => (typeof value === "string" && value ? value.split(",").map(Number) : []);

/** The seven days in one row of tick boxes; the answer is kept as "0,2". */
function dayRow(value: string, onChange: (value: string) => void) {
  const on = daysOf(value);
  return createElement("div", { className: "repeat-days", role: "group", "aria-label": "Days of the week" }, REPEAT_DAYS.map((d, i) => createElement("label", { key: d },
    createElement("input", { type: "checkbox", checked: on.includes(i), onChange: () => onChange((on.includes(i) ? on.filter((x) => x !== i) : [...on, i]).sort().join(",")) }), d)));
}

export function repeatFields(o: { optional?: boolean; max: number; untilMin?: string }): FieldSpec[] {
  const on = (v: FormValues) => !o.optional || Boolean(v.repeat_frequency);
  return [
    o.optional
      ? { name: "repeat_frequency", label: "Repeats", type: "select", placeholder: "Doesn't repeat", options: REPEAT_FREQUENCIES }
      : { name: "repeat_frequency", label: "How often", type: "select", required: true, defaultValue: "weekly", options: REPEAT_FREQUENCIES },
    { name: "repeat_every", label: "Every how many", type: "number", min: 1, max: o.max, defaultValue: "1", when: on, help: "1 means every time, 2 every other, and so on." },
    { name: "repeat_days", label: "Days of the week", type: "custom", render: dayRow, when: (v) => on(v) && v.repeat_frequency === "weekly" },
    { name: "repeat_until", label: "Last day (blank = for good)", type: "date", min: o.untilMin, when: on },
  ];
}

/** What the person chose, ready to send; null when it doesn't repeat. */
export function repeatFromValues(v: FormValues): RepeatBody | null {
  const frequency = typeof v.repeat_frequency === "string" ? v.repeat_frequency : "";
  if (!frequency) return null;
  const every = Number(typeof v.repeat_every === "string" ? v.repeat_every : "1");
  const until = typeof v.repeat_until === "string" ? v.repeat_until.trim() : "";
  return {
    frequency, interval: Number.isFinite(every) && every >= 1 ? Math.floor(every) : 1,
    weekdays: frequency === "weekly" ? daysOf(v.repeat_days) : [],
    until: until || null,
  };
}

/** A sentence for what's wrong with the choice, or null. `start` is the first day (a task's due date, an event's first day). */
export function repeatProblem(v: FormValues, o: { max: number; start?: string | null }): string | null {
  const r = repeatFromValues(v);
  if (!r) return null;
  const raw = typeof v.repeat_every === "string" ? v.repeat_every.trim() : "1";
  if (raw && (!/^\d+$/.test(raw) || Number(raw) < 1 || Number(raw) > o.max)) return `Choose a number from 1 to ${o.max} for how many.`;
  if (!o.start) return "Give a due date first: a task that repeats needs one.";
  if (r.until && r.until < o.start) return "The last day can't be before the first.";
  return null;
}

/** "Every week on Mon, Wed until 3 Jan 2027". */
export function repeatLine(r: { frequency: string; interval?: number; weekdays?: number[]; until?: string | null }): string {
  const unit = UNIT[r.frequency] || r.frequency;
  const n = r.interval && r.interval > 1 ? r.interval : 1;
  const days = r.frequency === "weekly" && r.weekdays?.length ? ` on ${r.weekdays.map((d) => REPEAT_DAYS[d]).filter(Boolean).join(", ")}` : "";
  return `${n > 1 ? `Every ${n} ${unit}s` : `Every ${unit}`}${days}${r.until ? ` until ${formatDate(r.until)}` : ""}`;
}
