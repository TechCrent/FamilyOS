/** D08 calendar: shapes and date helpers shared by the calendar and event screens. Pure, so they can be tested. */
import type { Repeat } from "./repeat.ts";

export type Calendar = {
  id: string;
  name: string;
  category: string;
  colour: string;
  visibility: string;
  my_access: "busy" | "view" | "edit" | "manage";
  /** Who can really see it: "Family", "Only me" or "Some people". */
  who_sees?: string;
  /** The Birthdays calendar: worked out by the server, nobody adds to it. */
  read_only?: boolean;
};

export type CalEvent = {
  id: string;
  calendar_id: string;
  starts_at: string;
  ends_at: string;
  all_day: boolean;
  busy_only: boolean;
  /** A private event whose people have all left: whoever runs the calendar may free the time. */
  can_free?: boolean;
  title?: string;
  location?: string;
  status?: string;
  repeats?: boolean;
  occurrence_start?: string | null;
  /** "birthday" on the Birthdays calendar: read-only, day and month only. */
  kind?: string;
};

export type Conflict = { title: string; starts_at: string; ends_at: string };

/** "2026-11-24" in local time. */
export function isoDate(d: Date) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** When an event (or this occurrence of a repeating one) starts. */
export function startOf(e: CalEvent) {
  return e.occurrence_start || e.starts_at;
}

/** The local day an event starts on. All-day dates are calendar dates, not instants. */
export function dayKey(e: CalEvent) {
  const s = startOf(e);
  if (e.all_day && /^\d{4}-\d{2}-\d{2}/.test(s)) return s.slice(0, 10);
  return isoDate(new Date(s));
}

/** Six weeks of days, Monday first, covering the month of `anchor`. */
export function monthGrid(anchor: Date): Date[] {
  const first = new Date(anchor.getFullYear(), anchor.getMonth(), 1);
  const offset = (first.getDay() + 6) % 7; // Monday = 0
  const start = new Date(first.getFullYear(), first.getMonth(), 1 - offset);
  return Array.from({ length: 42 }, (_, i) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + i));
}

/** Events grouped by local day, each day in time order. */
export function byDay(events: CalEvent[]) {
  const map = new Map<string, CalEvent[]>();
  for (const e of events) {
    const k = dayKey(e);
    map.set(k, [...(map.get(k) || []), e]);
  }
  for (const list of map.values()) list.sort((a, b) => (a.all_day === b.all_day ? startOf(a).localeCompare(startOf(b)) : a.all_day ? -1 : 1));
  return map;
}

/** "09:00 to 10:00", or "All day". */
export function timeRange(e: { all_day: boolean; starts_at: string; ends_at: string }) {
  if (e.all_day) return "All day";
  const f = (s: string) => new Date(s).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  return `${f(e.starts_at)} to ${f(e.ends_at)}`;
}

/** A valid "HH:MM" 24-hour time. */
export function isTime(value: string) {
  return /^([01]\d|2[0-3]):[0-5]\d$/.test(value.trim());
}
