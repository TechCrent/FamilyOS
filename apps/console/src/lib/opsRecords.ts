/** Operations, Records tab: what the server sends and the plain words the page shows for it. */
import { ago } from "./opsOverview.ts";

export type JobState = "failed" | "never" | "late" | "waiting" | "ok";
export type Job = {
  task: string; name: string; every_seconds: number | null; state: JobState; last_run_at: string | null; error: string;
  runs_24h: number; failures_24h: number;
};
export type JobRun = { id: string; status: string; started_at: string; finished_at: string | null; error: string };
export type Summary = {
  jobs: Job[];
  database: { applied: number; waiting: string[] };
  deployment: { label: string; region_name?: string | null; commit?: string | null; started_at?: string | null };
};
export type Release = {
  id: string; version: string; status: string; summary: string; rollback_reason: string; started_at: string | null; finished_at: string | null;
};
export type Backup = {
  id: string; kind: string; location: string; status: string; checksum: string; notes: string; started_at: string; finished_at: string | null;
  automatic: boolean; kept: boolean | null;
};
export type NightlyState = "ok" | "unknown" | "none" | "late" | "failed" | "missing";
export type NightlyPart = {
  key: string; name: string; state: NightlyState; line: string; copied_at: string | null; restore_tested: boolean; size: number | null;
};
export type Nightly = { set_up: boolean; state: NightlyState | "off"; parts: NightlyPart[] };
export type BackupList = { recovery_not_demonstrated: boolean; nightly?: Nightly; results: Backup[] };
export type Incident = {
  id: string; reference: string; severity: string; status: string; summary: string; same_operator: boolean;
  timeline: { at: string; text: string; status: string }[];
};
export type Change = { id: string; title: string; reason: string; status: string };
export type AccessRequest = { id: string; purpose: string; status: string; requested_by: string | null };
export type Equipment = {
  id: string; name: string; kind: string; discovered: boolean; version: string; location: string; responsible: string; notes: string;
};
export type Records = {
  summary: Summary; backups: BackupList; incidents: Incident[]; releases: Release[]; changes: Change[]; access: AccessRequest[]; equipment: Equipment[];
};

export const TABS = { jobs: "Background jobs", backups: "Backups", problems: "Problems", versions: "Versions", equipment: "Equipment" } as const;
export type TabKey = keyof typeof TABS;
export type Tile = { tab: TabKey; tone: "ok" | "warning" | "danger" | "muted"; line: string; more: string };

const CLOSED_INCIDENT = ["resolved", "reviewed"];
export const isOpen = (incident: Incident) => !CLOSED_INCIDENT.includes(incident.status);
export const needsAttention = (job: Job) => job.state === "failed" || job.state === "never" || job.state === "late";
const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** 60 → "every minute", 21600 → "every 6 hours", 86400 → "every day". */
export function everyText(seconds: number | null): string {
  if (!seconds) return "when needed";
  const units: [number, string][] = [[86400, "day"], [3600, "hour"], [60, "minute"]];
  const [size, unit] = units.find(([s]) => seconds >= s && seconds % s === 0) ?? [1, "second"];
  const n = seconds / size;
  return n === 1 ? `every ${unit}` : `every ${n} ${unit}s`;
}

export function jobWord(state: JobState): string {
  return { failed: "Failed", never: "Never ran", late: "Late", waiting: "Not run yet", ok: "Working" }[state];
}

/** "Runs every 5 minutes · last ran 2 min ago". */
export function jobLine(job: Job, now: Date = new Date()): string {
  const parts = [`Runs ${everyText(job.every_seconds)}`];
  if (job.last_run_at) parts.push(`last ran ${ago(job.last_run_at, now)}`);
  if (job.failures_24h) parts.push(`${job.failures_24h} of ${job.runs_24h} failed in 24 h`);
  return parts.join(" · ");
}

const NIGHTLY: Record<NightlyState, { word: string; tone: "success" | "warning" | "danger" }> = {
  ok: { word: "Safe", tone: "success" }, unknown: { word: "Can't check", tone: "warning" }, none: { word: "None yet", tone: "warning" },
  late: { word: "Late", tone: "warning" }, failed: { word: "Failed", tone: "danger" }, missing: { word: "Missing", tone: "danger" },
};
export const nightlyWord = (state: NightlyState) => NIGHTLY[state];

/** "Last good copy 3 h ago · 4.5 MB · restore tested". */
export function nightlyLine(part: NightlyPart, now: Date = new Date()): string {
  if (!part.copied_at) return "";
  const parts = [`Last good copy ${ago(part.copied_at, now)}`];
  if (part.size != null) parts.push(part.size < 100_000 ? "under 0.1 MB" : `${(part.size / 1_000_000).toFixed(1)} MB`);
  if (part.restore_tested) parts.push("restore tested");
  return parts.join(" · ");
}

/** The words on one line of the list. A nightly copy that is no longer in the storage is never called checked. */
export function backupWord(b: Backup): { word: string; tone: "success" | "warning" | "danger" | "neutral" } {
  if (b.status === "failed") return { word: "Failed", tone: "danger" };
  if (b.automatic && b.kept === false) return { word: "No longer kept", tone: "neutral" };
  if (b.status === "restore_tested") return { word: "Restore tested", tone: "success" };
  return b.status === "verified" ? { word: "Checked", tone: "success" } : { word: "Not checked", tone: "neutral" };
}

function backupTile({ backups }: Records, now: Date): Omit<Tile, "tab"> {
  const { nightly, results } = backups;
  if (nightly?.set_up && nightly.state !== "off") {
    const worst = nightly.parts.find((p) => p.state === nightly.state);
    const database = nightly.parts.find((p) => p.key === "database")?.copied_at;
    if (nightly.state === "ok") return { tone: "ok", line: `Copied ${ago(database, now)}`, more: "Database and files are safe" };
    const { word, tone } = NIGHTLY[nightly.state];
    return { tone: tone === "danger" ? "danger" : "warning", line: word, more: worst?.name ?? "" };
  }
  const checked = results.filter((b) => b.kind === "database" && (b.status === "verified" || b.status === "restore_tested"))
    .map(backupTime).sort().at(-1);
  return {
    tone: backups.recovery_not_demonstrated ? "warning" : "ok", line: checked ? `Checked ${ago(checked, now)}` : "None checked",
    more: "The database",
  };
}

export const backupTime = (backup: Backup) => backup.finished_at ?? backup.started_at;

/** The five answers at the top of the tab. */
export function tiles(records: Records, now: Date = new Date()): Tile[] {
  const { summary, incidents, changes, access, equipment } = records;
  const failed = summary.jobs.filter((j) => j.state === "failed").length;
  const late = summary.jobs.filter((j) => j.state === "late" || j.state === "never").length;
  const open = incidents.filter(isOpen).length;
  const waiting = summary.database.waiting.length;
  const proposed = changes.filter((c) => c.status === "proposed").length;
  const asked = access.filter((a) => a.status === "requested").length;
  const byHand = equipment.filter((e) => !e.discovered).length;
  return [
    {
      tab: "jobs", tone: failed ? "danger" : late ? "warning" : "ok",
      line: failed ? `${failed} failed` : late ? `${late} not on time` : "All working",
      more: failed && late ? `${late} not on time` : plural(summary.jobs.length, "job", "jobs"),
    },
    { tab: "backups", ...backupTile(records, now) },
    { tab: "problems", tone: open ? "danger" : "ok", line: open ? `${open} open` : "None open", more: `${incidents.length - open} solved` },
    {
      tab: "versions", tone: waiting || proposed ? "warning" : "ok",
      line: summary.deployment.commit ? `Running ${summary.deployment.commit}` : summary.deployment.label,
      more: waiting ? `${plural(waiting, "database change", "database changes")} waiting`
        : proposed ? `${plural(proposed, "change", "changes")} to decide` : `Started ${ago(summary.deployment.started_at, now)}`,
    },
    {
      tab: "equipment", tone: asked ? "warning" : "muted", line: byHand ? plural(byHand, "item", "items") : "Nothing added",
      more: asked ? `${plural(asked, "request", "requests")} to decide` : "No requests waiting",
    },
  ];
}
