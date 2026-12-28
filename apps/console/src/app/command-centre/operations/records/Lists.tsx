"use client";

/** Backups, problems, versions, and equipment and access. Everything here is written down: nothing runs or restores. */
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { text } from "@/components/ui/FormDialog";
import { Status } from "@/components/ui/Status";
import { labelFor, statusTone } from "@/lib/format";
import { ago } from "@/lib/opsOverview";
import { backupTime, backupWord, isOpen, nightlyLine, nightlyWord, type Records } from "@/lib/opsRecords";
import { List, Row, Section, type Actions } from "./shared";

const NEXT: Record<string, { to: string; does: string }> = {
  reported: { to: "acknowledged", does: "Mark as seen" },
  acknowledged: { to: "investigating", does: "Start looking into it" },
  investigating: { to: "mitigated", does: "Mark under control" },
  mitigated: { to: "resolved", does: "Mark solved" },
  resolved: { to: "reviewed", does: "Mark reviewed" },
};
const SEVERITY_TONE: Record<string, "danger" | "warning" | "neutral"> = { critical: "danger", high: "warning", medium: "warning", low: "neutral" };
const KINDS = ["network", "storage", "backup", "external", "database", "cache", "worker", "scheduler", "application", "client", "other"];
const TIMELINE_SHOWN = 3;
const choices = (values: string[]) => values.map((value) => ({ value, label: labelFor(value) }));

function Badge({ status }: { status: string }) {
  return <Status tone={statusTone(status)}>{labelFor(status)}</Status>;
}

function Menu({ label, actions }: { label: string; actions: MenuAction[] }) {
  return actions.some((a) => !a.hidden) ? <ActionMenu label={label} actions={actions} /> : null;
}

export function Backups({ records, act }: { records: Records; act: Actions }) {
  const { results, nightly, recovery_not_demonstrated: unproven } = records.backups;
  return (
    <Section title="Backups" intro="Copies of the family's data. The nightly ones are listed here by themselves; write down any you make yourself."
      action={<Button type="button" variant="secondary" size="small" onClick={() => act.ask({
        title: "Write down a backup", submit: "Save", fields: [
          { name: "kind", label: "What was copied", type: "select", required: true, defaultValue: "database", options: [
            { value: "database", label: "Database" }, { value: "storage", label: "Uploaded files" }, { value: "config", label: "Settings" }] },
          { name: "made", label: "When it was made", type: "datetime", required: true },
          { name: "location", label: "Where it is kept", type: "text", required: true },
          { name: "notes", label: "Notes", type: "textarea" },
        ],
        build: (v) => {
          const made = new Date(text(v, "made")).toISOString();
          return ["/ops/backups/", { kind: text(v, "kind"), location: text(v, "location"), notes: text(v, "notes"), started_at: made, finished_at: made }];
        },
      })}>Write down a backup</Button>}>
      {nightly?.set_up ? (
        <ul className="plain-list" aria-label="Nightly backups">
          {nightly.parts.map((p) => (
            <Row key={p.key} title={p.name} lines={[p.line, nightlyLine(p)]}
              side={<Status tone={nightlyWord(p.state).tone}>{nightlyWord(p.state).word}</Status>} />
          ))}
        </ul>
      ) : unproven ? <p className="ops-callout">There is no checked database backup from the last 7 days.</p> : null}
      <h3>Every run</h3>
      <List empty="No backups yet.">
        {results.map((b) => (
          <Row key={b.id} title={b.kind === "storage" ? "Uploaded files" : b.kind === "config" ? "Settings" : "Database"}
            lines={[`${b.status === "failed" ? "Tried" : "Made"} ${ago(backupTime(b))} · ${b.location}`, b.notes]}
            side={<><Status tone={backupWord(b).tone}>{backupWord(b).word}</Status>
              <Menu label={`Actions for the ${b.kind} backup`} actions={[
                { label: "Mark checked", hidden: b.automatic || (b.status !== "recorded" && b.status !== "verified"), onSelect: () => act.ask({
                  title: "Mark the backup checked", submit: "Mark checked",
                  fields: [{ name: "checksum", label: "Checksum", type: "text", required: true, help: "The file's SHA-256 code." }],
                  build: (v) => [`/ops/backups/${b.id}/verify/`, { checksum: text(v, "checksum") }] }) },
                { label: "Mark restore tested", hidden: b.automatic || b.status === "failed" || b.status === "restore_tested", onSelect: () => act.ask({
                  title: "Mark the backup restore tested", submit: "Mark restore tested",
                  fields: [{ name: "note", label: "What you restored and checked", type: "textarea", required: true }],
                  build: (v) => [`/ops/backups/${b.id}/restore-test/`, { note: text(v, "note") }] }) },
              ]} /></>} />
        ))}
      </List>
    </Section>
  );
}

export function Problems({ records, act }: { records: Records; act: Actions }) {
  const ordered = [...records.incidents].sort((a, b) => Number(isOpen(b)) - Number(isOpen(a)));
  return (
    <Section title="Problems" intro="Technical problems you report here and follow until they're solved."
      action={<Button type="button" variant="secondary" size="small" onClick={() => act.ask({
        title: "Report a problem", submit: "Report", fields: [
          { name: "summary", label: "What is wrong", type: "textarea", required: true },
          { name: "severity", label: "How serious", type: "select", required: true, defaultValue: "medium", options: choices(["low", "medium", "high", "critical"]) },
        ],
        build: (v) => ["/ops/incidents/", { summary: text(v, "summary"), severity: text(v, "severity") }],
      })}>Report a problem</Button>}>
      <List empty="No problems reported.">
        {ordered.map((incident) => {
          const next = NEXT[incident.status];
          return (
            <Row key={incident.id} title={incident.summary}
              lines={[incident.reference, ...incident.timeline.slice(-TIMELINE_SHOWN).map((e) => `${ago(e.at)} · ${labelFor(e.status)}: ${e.text}`),
                incident.same_operator && "Reviewed by the person who solved it."]}
              side={<>
                {isOpen(incident) ? <Status tone={SEVERITY_TONE[incident.severity] ?? "neutral"}>{labelFor(incident.severity)}</Status> : null}
                <Badge status={incident.status} />
                {next ? <Button type="button" size="small" variant="quiet" disabled={act.busy} onClick={() => act.ask({
                  title: next.does, submit: next.does,
                  fields: next.to === "resolved"
                    ? [{ name: "note", label: "How it was solved", type: "textarea", required: true }]
                    : [{ name: "note", label: "Note (optional)", type: "textarea" }],
                  build: (v) => [`/ops/incidents/${incident.id}/`, { action: next.to,
                    ...(next.to === "resolved" ? { confirmation: text(v, "note") } : text(v, "note") ? { note: text(v, "note") } : {}) }],
                })}>{next.does}</Button> : null}
              </>} />
          );
        })}
      </List>
    </Section>
  );
}

export function Versions({ records, act }: { records: Records; act: Actions }) {
  const { deployment, database } = records.summary;
  return (
    <>
      <Section title="Running now" intro="Read from the server.">
        <dl className="facts">
          <div><dt>Version</dt><dd>{deployment.commit ?? "Not known"}</dd></div>
          <div><dt>Where</dt><dd>{deployment.label}{deployment.region_name ? `, ${deployment.region_name}` : ""}</dd></div>
          <div><dt>Started</dt><dd>{ago(deployment.started_at)}</dd></div>
          <div><dt>Database</dt><dd>{database.waiting.length ? `${database.waiting.length} changes waiting: ${database.waiting.join(", ")}` : "Up to date"}</dd></div>
        </dl>
      </Section>
      <Section title="Version notes" intro="Versions you write down yourself. Updates go live without this."
        action={<Button type="button" variant="secondary" size="small" onClick={() => act.ask({
          title: "Write down a version", submit: "Save", fields: [
            { name: "version", label: "Version", type: "text", required: true },
            { name: "summary", label: "What changed", type: "textarea" },
          ],
          build: (v) => ["/ops/releases/", { version: text(v, "version"), summary: text(v, "summary") }],
        })}>Write down a version</Button>}>
        <List empty="No versions written down.">
          {records.releases.map((r) => {
            const go = (action: string) => act.send(`/ops/releases/${r.id}/`, { action });
            const at = r.finished_at ?? r.started_at;
            return (
              <Row key={r.id} title={r.version} lines={[at && ago(at), r.summary, r.rollback_reason && `Why it was undone: ${r.rollback_reason}`]}
                side={<><Badge status={r.status} /><Menu label={`Actions for version ${r.version}`} actions={[
                  { label: "Mark in progress", hidden: r.status !== "planned", onSelect: () => go("start") },
                  { label: "Mark completed", hidden: r.status !== "planned" && r.status !== "in_progress", onSelect: () => go("complete") },
                  { label: "Mark undone", destructive: true, hidden: r.status !== "in_progress" && r.status !== "completed", onSelect: () => act.ask({
                    title: `Mark ${r.version} undone`, submit: "Mark undone", destructive: true,
                    fields: [{ name: "reason", label: "Why it was undone", type: "textarea", required: true }],
                    build: (v) => [`/ops/releases/${r.id}/`, { action: "rollback", reason: text(v, "reason") }] }) },
                ]} /></>} />
            );
          })}
        </List>
      </Section>
      <Section title="Planned changes" intro="Someone other than the person who asked must approve."
        action={<Button type="button" variant="secondary" size="small" onClick={() => act.ask({
          title: "Propose a change", submit: "Propose", fields: [
            { name: "title", label: "What to change", type: "text", required: true },
            { name: "reason", label: "Why", type: "textarea", required: true },
          ],
          build: (v) => ["/ops/changes/", { title: text(v, "title"), reason: text(v, "reason") }],
        })}>Propose a change</Button>}>
        <List empty="No planned changes.">
          {records.changes.map((c) => {
            const go = (action: string) => act.send(`/ops/changes/${c.id}/`, { action });
            return (
              <Row key={c.id} title={c.title} lines={[c.reason]}
                side={<><Badge status={c.status} /><Menu label={`Actions for ${c.title}`} actions={[
                  { label: "Approve", hidden: c.status !== "proposed", onSelect: () => go("approve") },
                  { label: "Mark done", hidden: c.status !== "approved", onSelect: () => go("done") },
                  { label: "Reject", destructive: true, hidden: c.status !== "proposed", onSelect: () => go("reject") },
                ]} /></>} />
            );
          })}
        </List>
      </Section>
    </>
  );
}

export function EquipmentAndAccess({ records, act }: { records: Records; act: Actions }) {
  const byHand = records.equipment.filter((e) => !e.discovered);
  const found = records.equipment.filter((e) => e.discovered);
  return (
    <>
      <Section title="Equipment" intro="Things the checks can't see, such as a router, a backup disk or a web address."
        action={<Button type="button" variant="secondary" size="small" onClick={() => act.ask({
          title: "Add equipment", submit: "Add", fields: [
            { name: "name", label: "Name", type: "text", required: true },
            { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "network", options: choices(KINDS) },
            { name: "location", label: "Where it is", type: "text", help: "No passwords." },
            { name: "responsible", label: "Who looks after it", type: "text" },
          ],
          build: (v) => ["/ops/inventory/", {
            key: text(v, "name").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 64) || "item",
            name: text(v, "name"), kind: text(v, "kind"), location: text(v, "location"), responsible: text(v, "responsible"),
          }],
        })}>Add equipment</Button>}>
        <List empty="Nothing added.">
          {byHand.map((e) => <Row key={e.id} title={e.name}
            lines={[[labelFor(e.kind), e.location, e.responsible && `looked after by ${e.responsible}`].filter(Boolean).join(" · "), e.notes]} />)}
        </List>
        {found.length ? (
          <details className="ops-more">
            <summary>{found.length} parts found by the checks</summary>
            <ul className="plain-list">{found.map((e) => <Row key={e.id} title={e.name} lines={[e.version, e.location]} />)}</ul>
          </details>
        ) : null}
      </Section>
      <Section title="Access requests" intro="A written record of who asked for technical access. It opens no family records."
        action={<Button type="button" variant="secondary" size="small" onClick={() => act.ask({
          title: "Ask for access", submit: "Ask", fields: [{ name: "purpose", label: "What for", type: "textarea", required: true }],
          build: (v) => ["/ops/privileged-access/", { purpose: text(v, "purpose") }],
        })}>Ask for access</Button>}>
        <List empty="No requests.">
          {records.access.map((a) => (
            <Row key={a.id} title={a.purpose} lines={[a.requested_by && `Asked by ${a.requested_by}`]}
              side={<><Badge status={a.status} /><Menu label={`Actions for ${a.purpose}`} actions={[
                { label: "Close", hidden: a.status !== "requested", onSelect: () => act.send(`/ops/privileged-access/${a.id}/`, { action: "close" }) },
                { label: "Deny", destructive: true, hidden: a.status !== "requested", onSelect: () => act.send(`/ops/privileged-access/${a.id}/`, { action: "deny" }) },
              ]} /></>} />
          ))}
        </List>
      </Section>
    </>
  );
}
