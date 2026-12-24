"use client";

/**
 * D20 phases 2–4: releases, migrations, jobs, backups, incidents and changes.
 * Technical facts only. Every write is a record; nothing here deploys or restores.
 */
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { apiFetch } from "@/lib/api";
import { askForm } from "@/components/ui/ask";
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { Notice } from "@/components/ui/Notice";
import { Status } from "@/components/ui/Status";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { labelFor, statusTone } from "@/lib/format";
import { Part, Split } from "@/components/ui/Split";

type Release = {
  id: string;
  version: string;
  environment: string;
  status: string;
  summary: string;
  rollback_reason: string;
  effect: string;
};
type Migrations = { applied_count: number; unapplied_count: number; unapplied: string[] };
type Job = { id: string; task_name: string; status: string; retries: number; error: string; started_at: string; finished_at: string | null };
type Backup = { id: string; kind: string; location: string; status: string; checksum: string; notes: string };
type BackupList = { recovery_not_demonstrated: boolean; warning: string | null; note: string; results: Backup[] };
type Incident = {
  id: string;
  reference: string;
  severity: string;
  status: string;
  summary: string;
  same_operator: boolean;
  timeline: { at: string; text: string; status: string }[];
};
type Change = { id: string; title: string; reason: string; environment: string; status: string; effect: string };
type AccessRequest = { id: string; purpose: string; status: string; requested_by: string | null; data_access: false };
type AccessList = { data_access: false; results: AccessRequest[] };
type Integrity = { status: string; pending_migrations: number; effect: string };

const NEXT: Record<string, string> = {
  reported: "acknowledged",
  acknowledged: "investigating",
  investigating: "mitigated",
  mitigated: "resolved",
  resolved: "reviewed",
};
const SEVERITY_TONE: Record<string, "danger" | "warning" | "neutral"> = { critical: "danger", high: "warning", medium: "warning", low: "neutral" };
const label = (s: string) => labelFor(s);

function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}

function Block({ title, note, action, children }: { title: string; note?: ReactNode; action?: ReactNode; children: ReactNode }) {
  return (
    <section aria-label={title} className="ops-block">
      <div className="section-head">
        <h2>{title}</h2>
        {action}
      </div>
      {note ? <p className="muted small">{note}</p> : null}
      {children}
    </section>
  );
}

export function OperationsRecords({ lead }: { lead: ReactNode }) {
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [releases, setReleases] = useState<Release[] | null>(null);
  const [migrations, setMigrations] = useState<Migrations | null>(null);
  const [integrity, setIntegrity] = useState<Integrity | null>(null);
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [backups, setBackups] = useState<BackupList | null>(null);
  const [incidents, setIncidents] = useState<Incident[] | null>(null);
  const [changes, setChanges] = useState<Change[] | null>(null);
  const [access, setAccess] = useState<AccessList | null>(null);

  const load = useCallback(async () => {
    try {
      const [releaseRows, migrationRows, jobRows, backupRows, incidentRows, changeRows, accessRows] = await Promise.all([
        apiFetch<Release[]>("/ops/releases/", ctx()),
        apiFetch<Migrations>("/ops/migrations/", ctx()),
        apiFetch<Job[]>("/ops/jobs/", ctx()),
        apiFetch<BackupList>("/ops/backups/", ctx()),
        apiFetch<Incident[]>("/ops/incidents/", ctx()),
        apiFetch<Change[]>("/ops/changes/", ctx()),
        apiFetch<AccessList>("/ops/privileged-access/", ctx()),
      ]);
      setReleases(releaseRows);
      setMigrations(migrationRows);
      setJobs(jobRows);
      setBackups(backupRows);
      setIncidents(incidentRows);
      setChanges(changeRows);
      setAccess(accessRows);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load operations records");
      setReleases((current) => current ?? []);
      setMigrations((current) => current ?? { applied_count: 0, unapplied_count: 0, unapplied: [] });
      setJobs((current) => current ?? []);
      setBackups((current) => current ?? { recovery_not_demonstrated: true, warning: null, note: "", results: [] });
      setIncidents((current) => current ?? []);
      setChanges((current) => current ?? []);
      setAccess((current) => current ?? { data_access: false, results: [] });
    }
  }, []);

  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  async function send(path: string, body?: unknown, message?: string) {
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      await apiFetch(path, { method: "POST", ...ctx(), body: JSON.stringify(body ?? {}) });
      await load();
      if (message) setDone(message);
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save");
      return false;
    } finally {
      setBusy(false);
    }
  }

  /** A dialog that posts one record; errors stay in the dialog. */
  function dialog(title: string, submitLabel: string, fields: FieldSpec[], build: (v: FormValues) => [string, unknown], opts?: { intro?: string; destructive?: boolean }) {
    void askForm({
      title, submitLabel, fields, intro: opts?.intro, destructive: opts?.destructive,
      onSubmit: async (v) => {
        const [path, body] = build(v);
        await apiFetch(path, { method: "POST", ...ctx(), body: JSON.stringify(body ?? {}) });
        setError(null);
        void load();
      },
    });
  }

  async function runIntegrity() {
    setBusy(true);
    setError(null);
    try {
      setIntegrity(await apiFetch<Integrity>("/ops/integrity-check/", { method: "POST", ...ctx(), body: "{}" }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Integrity check failed");
    } finally {
      setBusy(false);
    }
  }

  const loading = <p className="muted small">Loading…</p>;

  return (
    <div className="ops-records">
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {done ? <Notice onDismiss={() => setDone(null)}>{done}</Notice> : null}

      <Split label="Operations" kind="pill" param="tab">
        {lead}
        <Part label="Releases">
          <Block
            title="Releases"
            note="A release here is a record. The running system stays as it is."
            action={<Button type="button" variant="secondary" size="small" onClick={() => dialog("Record a release", "Record release", [
              { name: "version", label: "Version", type: "text", required: true },
              { name: "summary", label: "Summary", type: "textarea" },
            ], (v) => ["/ops/releases/", { version: text(v, "version"), summary: text(v, "summary") }])}>Record a release</Button>}
          >
            {releases === null ? loading : releases.length ? (
              <ul className="plain-list">
                {releases.map((release) => {
                  const actions: MenuAction[] = [
                    { label: "Mark in progress", hidden: release.status !== "planned", onSelect: () => void send(`/ops/releases/${release.id}/`, { action: "start" }) },
                    { label: "Mark completed", hidden: !(release.status === "planned" || release.status === "in_progress"), onSelect: () => void send(`/ops/releases/${release.id}/`, { action: "complete" }) },
                    { label: "Mark rolled back", destructive: true, hidden: !(release.status === "in_progress" || release.status === "completed"), onSelect: () => dialog(`Roll back ${release.version}`, "Mark rolled back", [
                      { name: "reason", label: "Rollback reason", type: "textarea", required: true },
                    ], (v) => [`/ops/releases/${release.id}/`, { action: "rollback", reason: text(v, "reason") }], { destructive: true }) },
                  ];
                  return (
                    <li key={release.id}>
                      <span><strong>{release.version}</strong> <span className="muted small">{release.environment}</span>
                        {release.summary ? <span className="muted small block">{release.summary}</span> : null}
                        {release.rollback_reason ? <span className="muted small block">Rollback reason: {release.rollback_reason}</span> : null}</span>
                      <span className="cluster">
                        <Status tone={statusTone(release.status)}>{label(release.status)}</Status>
                        {actions.some((a) => !a.hidden) ? <ActionMenu label={`Actions for release ${release.version}`} actions={actions} /> : null}
                      </span>
                    </li>
                  );
                })}
              </ul>
            ) : <p className="empty-line">No releases recorded.</p>}
          </Block>
        </Part>

        <Part label="Database">
          <Block
            title="Database"
            note="Migration names are read from Django. The integrity check counts them and opens a connection. It applies nothing."
            action={<Button type="button" variant="secondary" size="small" disabled={busy} onClick={() => void runIntegrity()}>Run read-only integrity check</Button>}
          >
            {migrations === null ? loading : (
              <>
                <dl className="facts">
                  <div><dt>Applied</dt><dd className="num">{migrations.applied_count}</dd></div>
                  <div><dt>Waiting</dt><dd className="num">{migrations.unapplied_count}</dd></div>
                  {integrity ? <div><dt>Last integrity check</dt><dd><Status tone={statusTone(integrity.status)}>{label(integrity.status)}</Status> <span className="muted small">{integrity.pending_migrations} waiting</span></dd></div> : null}
                </dl>
                {migrations.unapplied.length ? (
                  <ul className="plain-list mono-list">
                    {migrations.unapplied.slice(0, 30).map((name) => <li key={name}><span>{name}</span></li>)}
                  </ul>
                ) : <p className="empty-line">No migrations waiting.</p>}
              </>
            )}
          </Block>
        </Part>

        <Part label="Jobs">
          <Block title="Jobs" note="Task name, status and exception class. Arguments are never stored, and jobs are not replayed from here.">
            {jobs === null ? loading : jobs.length ? (
              <ul className="plain-list">
                {jobs.map((job) => (
                  <li key={job.id}>
                    <span><strong>{job.task_name}</strong> <span className="muted small">{job.retries} {job.retries === 1 ? "retry" : "retries"}</span>
                      {job.error ? <span className="muted small block">{job.error}</span> : null}</span>
                    <Status tone={statusTone(job.status)}>{label(job.status)}</Status>
                  </li>
                ))}
              </ul>
            ) : <p className="empty-line">No job runs recorded.</p>}
          </Block>
        </Part>

        <Part label="Backups">
          <Block
            title="Backups"
            note={backups?.note || "Records of backups that already happened."}
            action={<Button type="button" variant="secondary" size="small" onClick={() => dialog("Record a backup that already happened", "Record backup", [
              { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "database", options: ["database", "storage", "config"].map((k) => ({ value: k, label: label(k) })) },
              { name: "location", label: "Location", type: "text", required: true, help: "A path or label." },
              { name: "notes", label: "Notes", type: "textarea" },
            ], (v) => ["/ops/backups/", { kind: text(v, "kind"), location: text(v, "location"), notes: text(v, "notes") }])}>Record a backup</Button>}
          >
            {backups?.recovery_not_demonstrated ? (
              <Notice tone="error">{backups.warning || "Recovery is not demonstrated."}</Notice>
            ) : backups ? (
              <p className="muted small">The latest database backup is verified and within 7 days. This is still a record of a check.</p>
            ) : null}
            {backups === null ? loading : backups.results.length ? (
              <ul className="plain-list">
                {backups.results.map((backup) => {
                  const actions: MenuAction[] = [
                    { label: "Mark verified", hidden: !(backup.status === "recorded" || backup.status === "verified"), onSelect: () => dialog("Mark the backup verified", "Mark verified", [
                      { name: "checksum", label: "Checksum", type: "text", required: true },
                    ], (v) => [`/ops/backups/${backup.id}/verify/`, { checksum: text(v, "checksum") }]) },
                    { label: "Mark restore-tested", hidden: !(backup.status !== "failed" && backup.status !== "restore_tested"), onSelect: () => dialog("Mark the backup restore-tested", "Mark restore-tested", [
                      { name: "note", label: "What was checked in the restore test", type: "textarea", required: true },
                    ], (v) => [`/ops/backups/${backup.id}/restore-test/`, { note: text(v, "note") }]) },
                  ];
                  return (
                    <li key={backup.id}>
                      <span><strong>{label(backup.kind)}</strong> <span className="muted small">{backup.location}</span>
                        <span className="muted small block">{[backup.checksum ? "Checksum recorded" : null, backup.notes || null].filter(Boolean).join(" · ")}</span></span>
                      <span className="cluster">
                        <Status tone={statusTone(backup.status)}>{label(backup.status)}</Status>
                        {actions.some((a) => !a.hidden) ? <ActionMenu label={`Actions for the ${backup.kind} backup`} actions={actions} /> : null}
                      </span>
                    </li>
                  );
                })}
              </ul>
            ) : <p className="empty-line">No backups recorded.</p>}
          </Block>
        </Part>

        <Part label="Technical incidents">
          <Block
            title="Technical incidents"
            note="Platform incidents only. Status moves one step at a time. This is separate from family welfare."
            action={<Button type="button" variant="secondary" size="small" onClick={() => dialog("Report a technical incident", "Report incident", [
              { name: "summary", label: "Summary", type: "textarea", required: true },
              { name: "severity", label: "Severity", type: "select", required: true, defaultValue: "medium", options: ["low", "medium", "high", "critical"].map((k) => ({ value: k, label: label(k) })) },
            ], (v) => ["/ops/incidents/", { summary: text(v, "summary"), severity: text(v, "severity") }])}>Report an incident</Button>}
          >
            {incidents === null ? loading : incidents.length ? (
              <ul className="plain-list">
                {incidents.map((incident) => {
                  const next = NEXT[incident.status];
                  return (
                    <li key={incident.id}>
                      <span>
                        <strong>{incident.summary}</strong> <span className="muted small">{incident.reference}</span>
                        {incident.timeline.slice(-3).map((entry, index) => (
                          <span key={`${incident.id}-${index}`} className="muted small block">{label(entry.status)}: {entry.text}</span>
                        ))}
                        {incident.same_operator ? <span className="muted small block">Reviewed by the same operator because they are the only technical operator.</span> : null}
                      </span>
                      <span className="cluster">
                        <Status tone={SEVERITY_TONE[incident.severity] || "neutral"}>{label(incident.severity)}</Status>
                        <Status tone={statusTone(incident.status)}>{label(incident.status)}</Status>
                        {next ? (
                          <Button type="button" size="small" variant="quiet" disabled={busy} onClick={() => dialog(`Mark ${label(next).toLowerCase()}`, `Mark ${label(next).toLowerCase()}`,
                            next === "resolved"
                              ? [{ name: "confirmation", label: "Written confirmation", type: "textarea", required: true }]
                              : [{ name: "note", label: "Timeline note", type: "textarea", help: "Optional." }],
                            (v) => [`/ops/incidents/${incident.id}/`, {
                              action: next,
                              ...(next === "resolved" ? { confirmation: text(v, "confirmation") } : text(v, "note") ? { note: text(v, "note") } : {}),
                            }])}>Mark {label(next).toLowerCase()}</Button>
                        ) : null}
                      </span>
                    </li>
                  );
                })}
              </ul>
            ) : <p className="empty-line">No technical incidents.</p>}
          </Block>
        </Part>

        <Part label="Changes">
          <Block
            title="Changes"
            note="Someone other than the requester approves. Marking a change done records that decision."
            action={<Button type="button" variant="secondary" size="small" onClick={() => dialog("Propose a change", "Propose change", [
              { name: "title", label: "Title", type: "text", required: true },
              { name: "reason", label: "Reason", type: "textarea", required: true },
            ], (v) => ["/ops/changes/", { title: text(v, "title"), reason: text(v, "reason") }])}>Propose a change</Button>}
          >
            {changes === null ? loading : changes.length ? (
              <ul className="plain-list">
                {changes.map((change) => {
                  const actions: MenuAction[] = [
                    { label: "Approve", hidden: change.status !== "proposed", onSelect: () => void send(`/ops/changes/${change.id}/`, { action: "approve" }, "Change approved.") },
                    { label: "Mark done", hidden: change.status !== "approved", onSelect: () => void send(`/ops/changes/${change.id}/`, { action: "done" }, "Change marked done.") },
                    { label: "Reject", destructive: true, hidden: change.status !== "proposed", onSelect: () => void send(`/ops/changes/${change.id}/`, { action: "reject" }, "Change rejected.") },
                  ];
                  return (
                    <li key={change.id}>
                      <span><strong>{change.title}</strong> <span className="muted small">{change.environment}</span>
                        <span className="muted small block">{change.reason}</span></span>
                      <span className="cluster">
                        <Status tone={statusTone(change.status)}>{label(change.status)}</Status>
                        {actions.some((a) => !a.hidden) ? <ActionMenu label={`Actions for ${change.title}`} actions={actions} /> : null}
                      </span>
                    </li>
                  );
                })}
              </ul>
            ) : <p className="empty-line">No change records.</p>}
          </Block>
        </Part>

        <Part label="Privileged access requests">
          <Block
            title="Privileged access requests"
            note="A second operator can deny or close a request. These requests never open family data, and nothing is granted from here."
            action={<Button type="button" variant="secondary" size="small" onClick={() => dialog("Request privileged access", "Request access", [
              { name: "purpose", label: "Purpose", type: "textarea", required: true },
            ], (v) => ["/ops/privileged-access/", { purpose: text(v, "purpose") }])}>Request access</Button>}
          >
            {access === null ? loading : access.results.length ? (
              <ul className="plain-list">
                {access.results.map((row) => (
                  <li key={row.id}>
                    <span><strong>{row.purpose}</strong> <span className="muted small">{row.requested_by ? `Requested by ${row.requested_by} · ` : ""}No data access</span></span>
                    <span className="cluster">
                      <Status tone={statusTone(row.status)}>{label(row.status)}</Status>
                      {row.status === "requested" ? (
                        <ActionMenu label={`Actions for ${row.purpose}`} actions={[
                          { label: "Close", onSelect: () => void send(`/ops/privileged-access/${row.id}/`, { action: "close" }) },
                          { label: "Deny", destructive: true, onSelect: () => void send(`/ops/privileged-access/${row.id}/`, { action: "deny" }) },
                        ]} />
                      ) : null}
                    </span>
                  </li>
                ))}
              </ul>
            ) : <p className="empty-line">No privileged access requests.</p>}
          </Block>
        </Part>
      </Split>
    </div>
  );
}
