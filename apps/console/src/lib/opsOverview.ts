/** Operations overview: the reply of GET /ops/overview/ and the plain words the page shows for it. */

export type OpsStatus = "ok" | "degraded" | "down" | "skipped" | "unknown";
export type Tone = "ok" | "warning" | "danger" | "muted" | "empty";

export type UptimeHour = { at: string; status: OpsStatus | null };
export type OpsCard = {
  key: string;
  name: string;
  parts: string[];
  status: OpsStatus;
  latency_ms: number | null;
  detail: Record<string, unknown>;
  checked_at: string | null;
  uptime: { hours: UptimeHour[]; percent: number | null };
};
export type Deployment = { label: string; environment: string; region?: string | null; version?: string | null; started_at?: string };
export type CostRow = {
  key: string;
  name: string;
  /** "fixed": the family listed it. "metered": the server counts it. */
  kind: "fixed" | "metered";
  /** The plan the family wrote in brackets, or "". */
  plan: string;
  /** The bill is at least this much, and goes up with use. */
  at_least: boolean;
  /** Why the figure is missing, or "". */
  why: string;
  spent_usd: number | null;
  spent_local: number | null;
  month_end_estimate_usd: number | null;
  month_end_estimate_local: number | null;
  questions?: number;
};
export type Issue = { key: string; severity: "down" | "attention" | "resolved"; title: string; body: string; at: string };
export type Overview = {
  status: {
    overall: OpsStatus;
    attention: number;
    down: number;
    environment: string;
    deployment: Deployment;
    checked_at: string | null;
  };
  cards: OpsCard[];
  plans: {
    local_currency: string | null;
    local_rate: number | null;
    rows: CostRow[];
    unread: string[];
    totals: { spent_usd: number; spent_local: number | null; month_end_estimate_usd: number; month_end_estimate_local: number | null; at_least: boolean };
  };
  issues: Issue[];
};

const TONES: Record<string, Tone> = { ok: "ok", degraded: "warning", down: "danger", skipped: "muted", unknown: "muted" };
export const WORDS: Record<string, string> = {
  ok: "Working", degraded: "Needs attention", down: "Down", skipped: "Not set up", unknown: "Unknown",
};

export function statusTone(status: string | null | undefined): Tone {
  return status ? TONES[status] ?? "muted" : "empty";
}

/** "12 s ago", "5 min ago", "3 h ago", "3 days ago". */
export function ago(value: string | null | undefined, now: Date = new Date()): string {
  if (!value) return "never";
  const seconds = Math.round((now.getTime() - new Date(value).getTime()) / 1000);
  if (seconds < 1) return "just now";
  if (seconds < 60) return `${seconds} s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  const days = Math.floor(seconds / 86400);
  return `${days} ${days === 1 ? "day" : "days"} ago`;
}

export function dollars(usd: number | null | undefined): string {
  return typeof usd === "number" ? `$${usd.toFixed(2)}` : "—";
}

/** Dollars, with the family's own currency beside them when it has set a rate. */
export function money(usd: number | null | undefined, local: number | null | undefined, currency: string | null | undefined): string {
  if (typeof usd !== "number" || typeof local !== "number" || !currency || currency === "USD") return dollars(usd);
  return `${dollars(usd)} · ${currency} ${local.toFixed(2)}`;
}

/** What the table says about how a cost is counted. */
export function countedHow(row: CostRow): string {
  if (row.why) return row.why;
  if (row.kind === "metered") return `${row.questions ?? 0} questions this month`;
  return row.at_least ? "Set by you: at least this, more with use" : "Set by you";
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const num = (v: unknown) => (typeof v === "number" ? v : 0);

/** Megabytes in the size people read: "412 MB", "4.1 GB". */
export function size(mb: number): string {
  return mb >= 1024 ? `${(mb / 1024).toFixed(1)} GB` : `${Math.round(mb)} MB`;
}

const YES_NO = (v: unknown) => (v ? "Yes" : "No");
const TIME = (v: unknown) => ago(String(v));
const SAME = (v: unknown) => (Array.isArray(v) ? v.join("; ") : String(v));
const NAME = (v: unknown) => SAME(v).charAt(0).toUpperCase() + SAME(v).slice(1);
/** The email service's name, from the word used in the settings. */
const SENDER = (v: unknown) => (v === "none" ? "Nothing set up" : v === "smtp" ? "Your own mail server" : NAME(v));

/** What each figure of a check is called, and how it reads. Anything not listed is technical and stays off the page. */
const DETAILS: Record<string, [string, (v: unknown) => string]> = {
  configuration_warnings: ["Settings to fix", SAME],
  environment: ["Runs as", SAME],
  development_key: ["Test encryption key", YES_NO],
  pending_migrations: ["Changes waiting", SAME],
  workers: ["Workers running", SAME],
  free_mb: ["Free", (v) => size(num(v))],
  total_mb: ["Size", (v) => size(num(v))],
  sender: ["Sent through", SENDER],
  address_refused: ["This server's address", (v) => (v ? "Refused by the email service" : "")],
  provider: ["Provider", NAME],
  model: ["Model", SAME],
  sent_24h: ["Sent in 24 h", SAME],
  failed_24h: ["Failed in 24 h", SAME],
  last_email_at: ["Last email", TIME],
  last_sent_at: ["Last notification", TIME],
  answers_today: ["Answers today", SAME],
  questions_this_month: ["Questions this month", SAME],
  cost_usd_this_month: ["Cost this month", (v) => dollars(Number(v))],
  last_error: ["Last question", SAME],
  reason: ["Why", SAME],
  http_status: ["Answered with", SAME],
  error: ["Error", SAME],
};

/** The drawer's details, in plain words. */
export function detailRows(detail: Record<string, unknown>): [string, string][] {
  return Object.entries(DETAILS)
    .filter(([key]) => {
      const v = detail[key];
      return v !== undefined && v !== null && v !== "" && !(Array.isArray(v) && v.length === 0);
    })
    .map(([key, [label, show]]): [string, string] => [label, show(detail[key])])
    .filter(([, shown]) => shown !== "");
}

/** The card's one-line state. */
export function cardLine(card: OpsCard): string {
  const d = card.detail;
  if (card.status === "skipped") return "Not set up";
  if (card.status === "down") return card.key === "email" || card.key === "push" ? "Not sending" : "Not answering";
  switch (card.key) {
    case "database":
      return num(d.pending_migrations) ? plural(num(d.pending_migrations), "change waiting", "changes waiting") : "Answering";
    case "worker":
      return plural(num(d.workers), "worker running", "workers running");
    case "storage":
      return typeof d.free_mb === "number" ? `${size(d.free_mb)} free` : "Answering";
    case "email":
    case "push":
      return d.last_failed ? "The last one didn't send" : `${num(d.sent_24h)} sent in 24 h`;
    case "familyai":
      if (d.last_error) return "Couldn't answer last time";
      return typeof d.reason === "string" && d.reason ? "Not ready" : plural(num(d.answers_today), "answer today", "answers today");
    case "server":
      return Array.isArray(d.configuration_warnings) && d.configuration_warnings.length ? "Settings need attention" : "Answering";
    case "console":
      return card.status === "ok" ? "Answering" : `Error ${num(d.http_status)}`;
    default:
      return "Answering";
  }
}

/** The status bar's sentence. */
export function overallLine(overall: OpsStatus, attention: number, deployment: Deployment): string {
  const state = overall === "ok" || attention === 0
    ? "All systems working"
    : `${plural(attention, "service needs", "services need")} attention`;
  const place = deployment.environment === "production" ? "" : ` (${deployment.environment})`;
  const where = `${deployment.label}${deployment.region ? `, ${deployment.region}` : ""}${place}`;
  const version = deployment.version ? ` · version ${deployment.version}` : "";
  return `${state} · ${where}${version}`;
}

/** Neighbouring hours with the same state, as one run each (for a light uptime bar). */
export function uptimeRuns(hours: UptimeHour[]): { status: OpsStatus | null; length: number; from: string; to: string }[] {
  const runs: { status: OpsStatus | null; length: number; from: string; to: string }[] = [];
  for (const hour of hours) {
    const last = runs[runs.length - 1];
    if (last && last.status === hour.status) {
      last.length += 1;
      last.to = hour.at;
    } else {
      runs.push({ status: hour.status, length: 1, from: hour.at, to: hour.at });
    }
  }
  return runs;
}
