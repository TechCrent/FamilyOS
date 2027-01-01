/** Calendar links for other apps, and handing one event to the phone's own calendar. */

export type Feed = {
  id: string;
  name: string;
  details: "full" | "busy";
  include_tasks: boolean;
  include_reminders: boolean;
  include_birthdays: boolean;
  last_used_at: string | null;
  created_at: string;
};
/** Only the answer to making or renewing a link carries the address, and only once. */
export type MadeFeed = Feed & { url: string; webcal_url: string };

/** Opens Google Calendar's "add this calendar" page for an address. */
export function googleAddUrl(webcalUrl: string): string {
  return `https://calendar.google.com/calendar/r?cid=${webcalUrl}`;
}

/** "Not used yet", or when a calendar app last asked for it. */
export function usedWords(last: string | null, relative: (value: string) => string): string {
  return last ? `Last used ${relative(last)}` : "Not used yet";
}

export function detailsWords(feed: Pick<Feed, "details">): string {
  return feed.details === "busy" ? "Busy times only" : "Full details";
}

export type PhoneEvent = {
  title: string;
  starts_at: string;
  ends_at: string;
  all_day?: boolean;
  location?: string;
  description?: string;
  repeat?: { frequency: string; interval: number; weekdays?: number[]; until: string | null } | null;
};

const BYDAY = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"];
const RULE = { daily: "DAILY", weekly: "WEEKLY", monthly: "MONTHLY", yearly: "YEARLY" } as Record<string, string>;
const DAY = 86_400_000;

/** The pieces Android's "add event" screen takes. An all-day event is given as the days in UTC, which is what it expects. */
export function insertExtras(ev: PhoneEvent): Record<string, string | number | boolean> {
  const start = new Date(ev.starts_at);
  const end = new Date(ev.ends_at);
  const extra: Record<string, string | number | boolean> = { title: ev.title };
  if (ev.all_day) {
    const first = Date.UTC(start.getFullYear(), start.getMonth(), start.getDate());
    const last = Date.UTC(end.getFullYear(), end.getMonth(), end.getDate());
    extra.allDay = true;
    extra.beginTime = first;
    extra.endTime = Math.max(first + DAY, last);
  } else {
    extra.beginTime = start.getTime();
    extra.endTime = end.getTime();
  }
  if (ev.location) extra.eventLocation = ev.location;
  if (ev.description) extra.description = ev.description;
  const frequency = ev.repeat ? RULE[ev.repeat.frequency] : undefined;
  if (frequency && ev.repeat) extra.rrule = `FREQ=${frequency}${ev.repeat.interval > 1 ? `;INTERVAL=${ev.repeat.interval}` : ""}${ev.repeat.frequency === "weekly" && ev.repeat.weekdays?.length ? `;BYDAY=${ev.repeat.weekdays.map((d) => BYDAY[d]).join(",")}` : ""}`;
  return extra;
}
