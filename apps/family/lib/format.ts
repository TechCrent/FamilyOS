// From apps/console/src/lib/format.ts (plus a RelativeTimeFormat fallback for Hermes), so both surfaces word server values the same way.
// One place to turn server values into words people read.
// Pages must not show raw enum keys, ISO strings, or seconds.

const LOCALE = "en-GB";

type DateInput = string | number | Date | null | undefined;

function toDate(value: DateInput): Date | null {
  if (value === null || value === undefined || value === "") return null;
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value;
  // A bare YYYY-MM-DD is a calendar date, not midnight UTC. Read it as local.
  if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const [y, m, d] = value.split("-").map(Number);
    return new Date(y, m - 1, d);
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** "21 Nov 2026". Adds the weekday when asked. */
export function formatDate(value: DateInput, options: { weekday?: boolean } = {}): string {
  const date = toDate(value);
  if (!date) return "";
  return date.toLocaleDateString(LOCALE, {
    day: "numeric",
    month: "short",
    year: "numeric",
    ...(options.weekday ? { weekday: "short" } : {}),
  });
}

/** "21 Nov 2026, 14:30". Never shows seconds. */
export function formatDateTime(value: DateInput): string {
  const date = toDate(value);
  if (!date) return "";
  return `${formatDate(date)}, ${formatTime(date)}`;
}

/** "14:30". */
export function formatTime(value: DateInput): string {
  const date = toDate(value);
  if (!date) return "";
  return date.toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit" });
}

const DIVISIONS: [number, Intl.RelativeTimeFormatUnit][] = [
  [60, "second"],
  [60, "minute"],
  [24, "hour"],
  [7, "day"],
  [4.34524, "week"],
  [12, "month"],
  [Number.POSITIVE_INFINITY, "year"],
];

/** "3 days ago", "in 2 weeks", "yesterday". */
export function formatRelative(value: DateInput, now: Date = new Date()): string {
  const date = toDate(value);
  if (!date) return "";
  // Hermes on Android may lack RelativeTimeFormat; fall back to plain English.
  const formatter =
    typeof Intl.RelativeTimeFormat === "function"
      ? new Intl.RelativeTimeFormat(LOCALE, { numeric: "auto" })
      : {
          format(n: number, unit: Intl.RelativeTimeFormatUnit) {
            if (unit === "second" && Math.abs(n) < 45) return "just now";
            if (unit === "day" && n === -1) return "yesterday";
            if (unit === "day" && n === 1) return "tomorrow";
            const words = `${Math.abs(n)} ${unit}${Math.abs(n) === 1 ? "" : "s"}`;
            return n < 0 ? `${words} ago` : `in ${words}`;
          },
        };
  let amount = (date.getTime() - now.getTime()) / 1000;
  for (const [size, unit] of DIVISIONS) {
    if (Math.abs(amount) < size) return formatter.format(Math.round(amount), unit);
    amount /= size;
  }
  return formatDate(date);
}

/** A due date in words: "Overdue by 3 days", "Due today", "Due in 5 days", or the date. */
/** "Due today at 14:30", or "Overdue since 14:30" once a timed task passes its time (develop-readiness R3). */
export function formatDueAt(value: DateInput, time?: string | null, overdue?: boolean, now: Date = new Date()): string {
  const base = formatDue(value, now);
  if (!time) return base;
  if (base === "Due today") return overdue ? `Overdue since ${time}` : `Due today at ${time}`;
  if (base.startsWith("Overdue")) return base;
  return `${base} at ${time}`;
}

export function formatDue(value: DateInput, now: Date = new Date()): string {
  const date = toDate(value);
  if (!date) return "";
  const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((startOfDay(date) - startOfDay(now)) / 86_400_000);
  if (days < 0) return `Overdue by ${-days} day${days === -1 ? "" : "s"}`;
  if (days === 0) return "Due today";
  if (days === 1) return "Due tomorrow";
  if (days <= 14) return `Due in ${days} days`;
  return `Due ${formatDate(date)}`;
}

/** The YYYY-MM-DD string a server date field expects, from a Date or input value. */
export function toDateParam(value: DateInput): string {
  const date = toDate(value);
  if (!date) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/** "GHS 1,250.00". Accepts the decimal strings the API sends. */
export function formatMoney(amount: string | number | null | undefined, currency?: string | null): string {
  if (amount === null || amount === undefined || amount === "") return "";
  const number = typeof amount === "number" ? amount : Number(amount);
  if (Number.isNaN(number)) return String(amount);
  if (currency) {
    try {
      return new Intl.NumberFormat(LOCALE, { style: "currency", currency, currencyDisplay: "code" })
        .format(number)
        .replace(/ /g, " ");
    } catch {
      // Unknown currency code: fall through to a plain number with the code.
    }
  }
  const plain = new Intl.NumberFormat(LOCALE, { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(number);
  return currency ? `${currency} ${plain}` : plain;
}

/** Whole numbers with separators: "1,204". */
export function formatCount(value: number | null | undefined): string {
  if (value === null || value === undefined) return "";
  return new Intl.NumberFormat(LOCALE).format(value);
}

// Words that read better than a mechanical conversion of the key.
const LABEL_OVERRIDES: Record<string, string> = {
  in_review: "In review",
  in_progress: "In progress",
  past_due: "Past due",
  rsvp: "RSVP",
  // Abbreviations stay in capitals.
  llc: "LLC",
  gedcom: "GEDCOM",
  id: "ID",
  ok: "OK",
  dob: "Date of birth",
  na: "Not applicable",
  n_a: "Not applicable",
};

/** "in_review" → "In review". Leaves ordinary text alone apart from the first letter. */
export function labelFor(value: string | null | undefined): string {
  if (!value) return "";
  const key = value.trim().toLowerCase();
  if (LABEL_OVERRIDES[key]) return LABEL_OVERRIDES[key];
  const words = value.replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1).toLowerCase();
}

/** A priority in words: the middle one is "Medium", stored as "normal". */
export function priorityLabel(priority: string | null | undefined): string {
  return priority === "normal" ? "Medium" : labelFor(priority);
}

export type StatusTone = "neutral" | "success" | "warning" | "danger" | "info";

const TONES: Record<string, StatusTone> = {};
const tone = (value: StatusTone, keys: string[]) => keys.forEach((key) => (TONES[key] = value));
tone("success", ["completed", "done", "approved", "verified", "active", "paid", "authorised", "accepted", "confirmed", "awarded", "resolved", "certified", "passed", "settled"]);
tone("warning", ["unpaid", "recorded", "pending", "awaiting_approval", "awaiting_verification", "needs_information", "reported", "in_review", "submitted", "under_review", "under_consultation", "awaiting", "draft", "proposed", "blocked", "on_hold", "overdue", "past_due", "due", "suspended", "expiring"]);
tone("danger", ["rejected", "declined", "cancelled", "canceled", "revoked", "failed", "emergency", "withdrawn", "disputed", "lost", "critical"]);
tone("info", ["in_progress", "open", "scheduled", "planned", "voting", "invited"]);

/** The colour hint for a status word. Colour always sits next to the word itself. */
export function statusTone(status: string | null | undefined): StatusTone {
  if (!status) return "neutral";
  return TONES[status.trim().toLowerCase()] || "neutral";
}

/** A person's display name from whatever the payload carries. */
export function personName(person: { preferred_name?: string | null; display_name?: string | null; legal_name?: string | null; full_name?: string | null; username?: string | null } | null | undefined): string {
  if (!person) return "";
  return person.preferred_name || person.display_name || person.full_name || person.legal_name || person.username || "";
}

/** A percentage without trailing zeros: "40.000" → "40%", "12.50" → "12.5%". */
export function formatPercent(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "";
  const n = Number(value);
  return Number.isFinite(n) ? `${n}%` : `${value}%`;
}
