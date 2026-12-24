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
  spent_usd: number;
  spent_local: number | null;
  month_end_estimate_usd: number;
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
    totals: { spent_usd: number; spent_local: number | null; month_end_estimate_usd: number; month_end_estimate_local: number | null };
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

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
const num = (v: unknown) => (typeof v === "number" ? v : 0);

/** The card's one-line state. */
export function cardLine(card: OpsCard): string {
  const d = card.detail;
  if (card.status === "skipped") return "Not set up";
  if (card.status === "down") return "Not answering";
  switch (card.key) {
    case "database":
      return num(d.pending_migrations) ? plural(num(d.pending_migrations), "change waiting", "changes waiting") : "Answering";
    case "worker":
      return plural(num(d.workers), "worker running", "workers running");
    case "storage":
      return typeof d.free_gb === "number" ? `${d.free_gb} GB free` : "Answering";
    case "email":
    case "push":
      return num(d.failed_24h) ? `${num(d.failed_24h)} failed today` : `${num(d.sent_24h)} sent today`;
    case "familyai":
      return typeof d.reason === "string" && d.reason ? "Not ready" : plural(num(d.answers_today), "answer today", "answers today");
    case "server":
      return Array.isArray(d.configuration_warnings) && d.configuration_warnings.length ? "Settings need attention" : "Answering";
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
