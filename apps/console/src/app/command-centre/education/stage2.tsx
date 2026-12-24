"use client";

/**
 * D16 Stage 2: a person's courses and results, qualifications, applications,
 * skills, goals, projects and achievements, plus the family's opportunities,
 * programmes, resources, mentoring and support requests.
 */
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { apiFetch } from "@/lib/api";
import { askForm } from "@/components/ui/ask";
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { Notice } from "@/components/ui/Notice";
import { TabStrip } from "@/components/ui/TabStrip";
import { Status } from "@/components/ui/Status";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { formatDate, labelFor, statusTone } from "@/lib/format";

type Rec = Record<string, unknown> & { id: string; kind: string; verification: string; source: string; title?: string; name?: string; status?: string;
  note?: string; results?: { id: string; title: string; score: string | null; max_score: string | null; grade: string; weight: string | null; source: string }[];
  milestones?: { title: string; due?: string; done_on?: string | null; done?: boolean }[]; checklist?: { item: string; done: boolean }[] };
type Calc = { grading_system: string; grading_version: number | null; periods: { period: string; average: string | null; gpa: string | null }[];
  cumulative_average: string | null; cumulative_gpa: string | null; credits_earned: string; includes_unverified: boolean; note: string };
type Records = { can_edit: boolean; calculations?: Calc[] } & Record<string, unknown>;
type Family = {
  options: Record<string, string[]>; can: { verify: boolean; programmes: boolean; coordinate: boolean; administer: boolean };
  grading_systems: { id: string; name: string; kind: string; version: number; current: boolean }[];
  opportunities: { id: string; name: string; sponsor: string; kind: string; deadline: string | null; verification: string; open: boolean; added_by: string | null }[];
  programmes: { id: string; title: string; kind: string; status: string; sessions: { id: string; title: string; on: string }[]; is_organiser: boolean;
    participant_count: number; me: { attended: string[]; completed: boolean; certificate_issued_on: string | null } | null;
    participants?: { id: string; name: string; attended: string[]; completed: boolean }[] }[];
  resources: { id: string; title: string; author: string; kind: string; subject: string; url: string; shared: boolean; mine: boolean; collection: string; licence: string }[];
  mentorships: { id: string; mentee: string; mentor: string; purpose: string; status: string; awaiting: string[]; my_role: string[];
    notes?: { by: string | null; text: string; private: boolean }[] }[];
  assistance: { id: string; person: string; category: string; description: string; status: string; finance_reference: string; can_coordinate: boolean }[];
};

const label = (s: string) => labelFor(s || "");
const ctx = () => ({ token: getToken(), familyGroupId: getFamilyGroupId() });
function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/education${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}
const act = <T,>(a: string, body: unknown) => call<T>(`/actions/${a}/`, "POST", body);
const msg = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");
const KINDS: [string, string][] = [["course", "Courses and results"], ["qualification", "Qualifications"], ["application", "Applications"],
  ["funding_application", "Funding applications"], ["skill", "Skills"], ["goal", "Learning goals"], ["project", "Research and projects"], ["achievement", "Achievements"]];
const STATUS_OPTIONS: Record<string, string> = { course: "course_status", qualification: "qualification_status", application: "application_status",
  funding_application: "funding_status", goal: "goal_status", project: "project_status" };
const opts = (values: string[] | undefined) => (values || []).map((o) => ({ value: o, label: label(o) }));
const today = () => new Date().toISOString().slice(0, 10);

export function Verification({ value }: { value: string }) {
  if (value === "verified") return <Status tone="success">Verified</Status>;
  if (value === "documented") return <Status tone="neutral">Documented</Status>;
  return <Status tone="warning">Self-reported</Status>;
}

/** Shared by both panels: a form dialog that runs one action, then reloads. Errors stay in the dialog. */
function useDialog(load: () => Promise<unknown>, setInfo: (s: string | null) => void, setError: (s: string | null) => void) {
  return (title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, done?: string | ((out: unknown) => string), intro?: string) => {
    void askForm({
      title, submitLabel, fields, intro,
      onSubmit: async (v) => {
        const out = await send(v);
        setError(null);
        setInfo((typeof done === "function" ? done(out) : done) || null);
        void load();
      },
    });
  };
}

function recordFields(tab: string, fam: Family): FieldSpec[] {
  const o = fam.options;
  switch (tab) {
    case "course": return [
      { name: "title", label: "Course title", type: "text", required: true },
      { name: "period", label: "Period", type: "text", placeholder: "For example, 2025 Semester 1" },
      { name: "credits", label: "Credits", type: "text" },
      { name: "grading_system_id", label: "Grading system", type: "select", placeholder: "None", options: fam.grading_systems.filter((g) => g.current).map((g) => ({ value: g.id, label: `${g.name} v${g.version}` })) },
    ];
    case "qualification": return [
      { name: "kind", label: "Type", type: "select", required: true, placeholder: "Choose", options: opts(o.qualification_kinds) },
      { name: "title", label: "Qualification title", type: "text", required: true },
      { name: "awarding_body", label: "Awarding body", type: "text" },
      { name: "status", label: "Status", type: "select", required: true, placeholder: "Choose", options: opts(o.qualification_status) },
      { name: "completed_on", label: "Completed on", type: "date" },
      { name: "expires_on", label: "Expires on", type: "date" },
    ];
    case "application": return [
      { name: "institution_name", label: "Institution", type: "text", required: true },
      { name: "programme_name", label: "Programme", type: "text" },
      { name: "status", label: "Status", type: "select", required: true, placeholder: "Choose", options: opts(o.application_status) },
      { name: "deadline", label: "Deadline", type: "date" },
    ];
    case "funding_application": return [
      { name: "opportunity_id", label: "Opportunity", type: "select", required: true, placeholder: "Choose", options: fam.opportunities.map((x) => ({ value: x.id, label: x.name })) },
      { name: "status", label: "Status", type: "select", required: true, placeholder: "Choose", options: opts(o.funding_status) },
    ];
    case "skill": return [
      { name: "name", label: "Skill", type: "text", required: true },
      { name: "category", label: "Category", type: "select", required: true, placeholder: "Choose", options: opts(o.skill_categories) },
      { name: "level", label: "Level", type: "select", required: true, placeholder: "Choose", options: opts(o.skill_levels) },
      { name: "basis", label: "Assessed by", type: "select", required: true, placeholder: "Choose", options: opts((o.skill_basis || []).filter((b) => b !== "verified")) },
    ];
    case "goal": return [
      { name: "title", label: "Goal", type: "text", required: true },
      { name: "category", label: "Category", type: "select", required: true, placeholder: "Choose", options: opts(o.goal_categories) },
      { name: "target_level", label: "Target level", type: "text" },
      { name: "target_date", label: "Target date", type: "date" },
    ];
    case "project": return [
      { name: "title", label: "Project title", type: "text", required: true },
      { name: "supervisor", label: "Supervisor", type: "text" },
      { name: "area", label: "Research area", type: "text" },
      { name: "status", label: "Status", type: "select", required: true, placeholder: "Choose", options: opts(o.project_status) },
    ];
    case "achievement": return [
      { name: "kind", label: "Type", type: "select", required: true, placeholder: "Choose", options: opts(o.achievement_kinds) },
      { name: "title", label: "Achievement", type: "text", required: true },
      { name: "issuer", label: "Awarded by", type: "text" },
      { name: "achieved_on", label: "Date", type: "date" },
      { name: "portfolio", label: "Show in my family portfolio", type: "checkbox" },
    ];
    default: return [];
  }
}

export function PersonRecords({ personId, title }: { personId: string; title?: string }) {
  const [data, setData] = useState<Records | null>(null);
  const [fam, setFam] = useState<Family | null>(null);
  const [chosen, setTab] = useState("course");
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      const [r, f] = await Promise.all([call<Records>(`/records/${personId}/`), call<Family>("/family/")]);
      setData(r);
      setFam(f);
    } catch (e) { setError(msg(e)); }
  }, [personId]);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);
  const dialog = useDialog(load, setInfo, setError);
  async function run(fn: () => Promise<unknown>, done?: string) {
    setError(null);
    try { await fn(); if (done) setInfo(done); await load(); } catch (e) { setError(msg(e)); setInfo(null); }
  }
  if (!data || !fam) return error ? <Notice tone="error">{error}</Notice> : <p className="muted">Loading…</p>;
  const tabs = KINDS.filter(([k]) => k in data);
  // Open on a section the viewer can actually see.
  const tab = tabs.some(([k]) => k === chosen) ? chosen : tabs[0]?.[0] || chosen;
  const items = (data[tab] as Rec[] | undefined) || [];
  const tabLabel = KINDS.find(([k]) => k === tab)?.[1] || label(tab);

  function addRecord() {
    dialog(`Add to ${tabLabel.toLowerCase()}`, "Add", recordFields(tab, fam as Family), (v) => {
      const out: Record<string, unknown> = {};
      for (const [k, value] of Object.entries(v)) if (k !== "portfolio" && typeof value === "string" && value) out[k] = value;
      if (tab === "achievement") out.portfolios = v.portfolio === true ? ["family"] : [];
      if (tab === "course") out.status = "in_progress";
      return act("record", { person_id: personId, kind: tab, data: out });
    }, "Recorded (self-reported until verified).");
  }

  function rowActions(r: Rec): MenuAction[] {
    const statusChoices = (fam as Family).options[STATUS_OPTIONS[tab] || ""] || [];
    return [
      { label: "Add a result", hidden: !(data?.can_edit && tab === "course"), onSelect: () => dialog("Add a result", "Add result", [
        { name: "title", label: "Assessment", type: "text", required: true, placeholder: "For example, Final exam" },
        { name: "score", label: "Score", type: "number", required: true, step: 0.01 },
        { name: "max_score", label: "Out of", type: "number", required: true, defaultValue: "100", step: 0.01 },
        { name: "weight", label: "Weight (%)", type: "number", step: 0.01, help: "Leave blank if it isn't weighted." },
      ], (v) => act("result", { course_id: r.id, kind: "exam", title: text(v, "title"), score: text(v, "score"), max_score: text(v, "max_score"), weight: text(v, "weight") || null }), "Result added.") },
      { label: "Change status", hidden: !(data?.can_edit && "status" in r), onSelect: () => dialog("Change the status", "Save", [
        { name: "status", label: "Status", type: "select", required: true, defaultValue: String(r.status || ""), options: opts(statusChoices) },
        ...(tab === "qualification" ? [{ name: "completed_on", label: "Completed on", type: "date", defaultValue: today(), help: "Used when it's completed or awarded." } as FieldSpec] : []),
      ], (v) => {
        const st = text(v, "status");
        const extra: Record<string, string> = {};
        if (tab === "qualification" && ["completed", "awarded"].includes(st)) extra.completed_on = text(v, "completed_on");
        return act("record-update", { kind: tab, id: r.id, data: { status: st, ...extra } });
      }, "Updated.") },
      { label: "Add a milestone", hidden: !(data?.can_edit && (tab === "goal" || tab === "project")), onSelect: () => dialog("Add a milestone", "Add milestone", [
        { name: "title", label: "Milestone", type: "text", required: true },
        { name: "due", label: "Due", type: "date" },
        { name: "make_task", label: "Create a task for it", type: "checkbox" },
      ], (v) => act("milestone", { kind: tab, id: r.id, title: text(v, "title"), due: text(v, "due"), make_task: v.make_task === true }), "Milestone added.") },
      { label: "Add to the checklist", hidden: !(data?.can_edit && tab === "application"), onSelect: () => dialog("Add to the checklist", "Add", [
        { name: "item", label: "Document or step needed", type: "text", required: true },
      ], (v) => act("checklist", { id: r.id, item: text(v, "item") }), "Added.") },
      { label: "Verify", hidden: !((fam as Family).can.verify && r.verification !== "verified"), onSelect: () => dialog("Verify the record", "Verify", [
        { name: "note", label: "What did you check?", type: "textarea", required: true },
      ], (v) => act("record-verify", { kind: tab, id: r.id, note: text(v, "note") }), "Verified.") },
    ];
  }

  return (
    <section aria-label={title || "Education records"} className="edu-records">
      <div className="section-head">
        <h2>{title || "Records"}</h2>
        {data.can_edit ? <Button type="button" variant="secondary" size="small" onClick={addRecord}>Add</Button> : null}
      </div>
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {info ? <Notice onDismiss={() => setInfo(null)}>{info}</Notice> : null}
      <TabStrip label="Kind of record" value={tab} onChange={setTab} tabs={tabs.map(([k, l]) => ({ id: k, label: l }))} />
      {tab === "course" && data.calculations?.length ? (
        <div className="edu-calcs" aria-label="Calculations">
          {data.calculations.map((c) => (
            <p key={c.grading_system}>
              <strong>{c.grading_system}{c.grading_version ? ` v${c.grading_version}` : ""}</strong>{" "}
              {[c.cumulative_gpa ? `GPA ${c.cumulative_gpa}` : null, c.cumulative_average ? `Average ${c.cumulative_average}%` : null, `${c.credits_earned} credits`].filter(Boolean).join(" · ")}
              <span className="muted small block">{c.includes_unverified ? "Includes self-reported results. " : ""}{c.note}</span>
            </p>
          ))}
        </div>
      ) : null}
      {items.length ? (
        <ul className="plain-list">
          {items.map((r) => {
            const actions = rowActions(r);
            const name = (r.title || r.name || (r.opportunity as { name?: string })?.name || r.institution_name) as string;
            const facts = [label(String(r.status || r.level || r.category || r.kind || "")), r.source === "imported" ? "Imported" : null].filter(Boolean).join(" · ");
            return (
              <li key={r.id} aria-label={`${label(tab)} ${r.title || r.name || ""}`}>
                <span>
                  <strong>{name}</strong> <span className="muted small">{facts}</span>
                  {r.note ? <span className="muted small block">{r.note}</span> : null}
                  {r.results ? (
                    <span className="block">
                      {r.results.map((x) => <span key={x.id} className="muted small block">{x.title}: {x.score !== null ? `${x.score}/${x.max_score}` : x.grade}{x.weight ? ` (weight ${x.weight}%)` : ""}</span>)}
                      {r.final_mark ? <span className="small block">Final: {String(r.final_mark)}% {String(r.final_grade || "")}</span> : null}
                    </span>
                  ) : null}
                  {r.milestones?.length ? (
                    <span className="check-lines">
                      {r.milestones.map((m, i) => {
                        const done = Boolean(m.done_on || m.done);
                        return (
                          <span key={i} className={`check-line${done ? " done" : ""}`}>
                            <span aria-hidden="true">{done ? "✓" : "○"}</span> {m.title}{m.due ? <span className="muted"> · by {formatDate(m.due)}</span> : null}
                            {data.can_edit && !done ? <Button type="button" size="small" variant="quiet" onClick={() => void run(() => act("milestone", { kind: tab, id: r.id, index: i, done: true }), "Milestone done.")}>Done</Button> : null}
                          </span>
                        );
                      })}
                    </span>
                  ) : null}
                  {r.checklist?.length ? (
                    <span className="check-lines">
                      {r.checklist.map((c, i) => (
                        <span key={i} className={`check-line${c.done ? " done" : ""}`}>
                          <span aria-hidden="true">{c.done ? "✓" : "○"}</span> {c.item}
                          {data.can_edit && !c.done ? <Button type="button" size="small" variant="quiet" onClick={() => void run(() => act("checklist", { id: r.id, index: i, done: true }), "Ticked off.")}>Done</Button> : null}
                        </span>
                      ))}
                    </span>
                  ) : null}
                </span>
                <span className="cluster">
                  <Verification value={r.verification} />
                  {actions.some((a) => !a.hidden) ? <ActionMenu label={`Actions for ${name}`} actions={actions} /> : null}
                </span>
              </li>
            );
          })}
        </ul>
      ) : <p className="empty-line">Nothing yet.</p>}
    </section>
  );
}

function Part({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section aria-label={title}>
      <div className="section-head"><h3>{title}</h3>{action}</div>
      {children}
    </section>
  );
}

export function FamilyLearning() {
  const [fam, setFam] = useState<Family | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const load = useCallback(() => call<Family>("/family/").then(setFam).catch((e) => setError(msg(e))), []);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);
  const dialog = useDialog(load, setInfo, setError);
  async function run(fn: () => Promise<unknown>, done?: string) {
    setError(null);
    try { await fn(); if (done) setInfo(done); await load(); } catch (e) { setError(msg(e)); setInfo(null); }
  }
  if (!fam) return null;
  const o = fam.options;
  const small = (t: string, onClick: () => void) => <Button type="button" variant="secondary" size="small" onClick={onClick}>{t}</Button>;

  return (
    <section aria-label="Family learning" className="family-learning">
      <h2>Family learning</h2>
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {info ? <Notice onDismiss={() => setInfo(null)}>{info}</Notice> : null}

      <Part title="Scholarships and funding" action={small("Add an opportunity", () => dialog("Add an opportunity", "Add", [
        { name: "name", label: "Name of the scholarship or grant", type: "text", required: true },
        { name: "kind", label: "Type", type: "select", required: true, defaultValue: "scholarship", options: opts(o.funding_kinds) },
        { name: "sponsor", label: "Sponsor", type: "text" },
        { name: "deadline", label: "Deadline", type: "date" },
        { name: "source_url", label: "Official link", type: "url" },
      ], (v) => act("opportunity", { name: text(v, "name"), kind: text(v, "kind"), sponsor: text(v, "sponsor"), deadline: text(v, "deadline"), source_url: text(v, "source_url") }),
      "Added; someone else will check it."))}>
        {fam.opportunities.length ? (
          <ul className="plain-list">{fam.opportunities.map((x) => (
            <li key={x.id} aria-label={`Opportunity ${x.name}`}>
              <span><strong>{x.name}</strong> <span className="muted small">{label(x.kind)}{x.sponsor ? ` · ${x.sponsor}` : ""}</span>
                <span className="muted small block">{[x.deadline ? `Closes ${formatDate(x.deadline)}` : null, x.added_by ? `Added by ${x.added_by}` : null].filter(Boolean).join(" · ")}</span></span>
              <span className="cluster">
                <Status tone={x.verification === "verified" ? "success" : "warning"}>{x.verification === "verified" ? "Checked" : "Not yet checked"}</Status>
                {fam.can.verify && x.verification !== "verified" ? <Button type="button" size="small" variant="quiet" onClick={() => dialog("Mark the opportunity checked", "Mark checked", [
                  { name: "note", label: "What did you check?", type: "text", required: true, placeholder: "For example, the official website" },
                ], (v) => act("opportunity-check", { id: x.id, note: text(v, "note") }), "Marked as checked.")}>Mark checked</Button> : null}
              </span>
            </li>))}</ul>
        ) : <p className="empty-line">None recorded.</p>}
      </Part>

      <Part title="Programmes" action={fam.can.programmes ? small("New programme", () => dialog("New programme", "Create programme", [
        { name: "title", label: "Programme title", type: "text", required: true },
        { name: "kind", label: "Type", type: "select", required: true, defaultValue: "learning_day", options: opts(o.programme_kinds) },
        { name: "certificate_on_completion", label: "Give a certificate on completion", type: "checkbox" },
      ], (v) => act("programme", { title: text(v, "title"), kind: text(v, "kind"), certificate_on_completion: v.certificate_on_completion === true }), "Programme created.")) : undefined}>
        {fam.programmes.length ? (
          <ul className="plain-list">{fam.programmes.map((p) => (
            <li key={p.id} aria-label={`Programme ${p.title}`}>
              <span>
                <strong>{p.title}</strong> <span className="muted small">{label(p.kind)} · {p.participant_count} taking part</span>
                {p.me ? <span className="muted small block">You&apos;re in{p.me.completed ? " · Completed" : ""}{p.me.certificate_issued_on ? " · Certificate issued" : ""}</span> : null}
                {p.sessions.length ? <span className="muted small block">Sessions: {p.sessions.map((s) => `${s.title}${s.on ? ` (${formatDate(s.on)})` : ""}`).join(", ")}</span> : null}
                {p.is_organiser && (p.participants || []).length ? (
                  <span className="check-lines">
                    {(p.participants || []).map((x) => (
                      <span key={x.id} className={`check-line${x.completed ? " done" : ""}`}>
                        <span aria-hidden="true">{x.completed ? "✓" : "○"}</span> {x.name}
                        {!x.completed ? (
                          <>
                            {p.sessions.length ? <Button type="button" size="small" variant="quiet" onClick={() => void run(() => act("programme-act", { id: p.id, step: "attendance", participant_id: x.id, session_id: p.sessions[p.sessions.length - 1].id }), "Attendance recorded.")}>Attended</Button> : null}
                            <Button type="button" size="small" variant="quiet" onClick={() => void run(() => act("programme-act", { id: p.id, step: "complete", participant_id: x.id }), "Completed.")}>Completed</Button>
                          </>
                        ) : null}
                      </span>
                    ))}
                  </span>
                ) : null}
              </span>
              <span className="cluster">
                <Status tone={statusTone(p.status)}>{label(p.status)}</Status>
                {!p.me ? <Button type="button" size="small" variant="quiet" onClick={() => void run(() => act("programme-act", { id: p.id, step: "join" }), "Joined.")}>Join</Button> : null}
                {p.is_organiser ? <Button type="button" size="small" variant="quiet" onClick={() => dialog("Add a session", "Add session", [
                  { name: "title", label: "Session title", type: "text", required: true },
                  { name: "on", label: "Date", type: "date" },
                ], (v) => act("programme-act", { id: p.id, step: "session", title: text(v, "title"), on: text(v, "on") }), "Session added.")}>Add session</Button> : null}
              </span>
            </li>))}</ul>
        ) : <p className="empty-line">None yet.</p>}
      </Part>

      <Part title="Mentoring" action={small("Find a mentor", () => dialog("Find a mentor", "Propose", [
        { name: "mentor_username", label: "Mentor", type: "person", help: "Leave blank for someone without the family app." },
        { name: "mentor_name", label: "Mentor's name", type: "text", help: "Only for someone without the family app." },
        { name: "purpose", label: "What is the mentoring for?", type: "textarea", required: true },
      ], (v) => {
        const u = text(v, "mentor_username");
        const n = u ? "" : text(v, "mentor_name");
        if (!u && !n) throw new Error("Choose the mentor, or give their name.");
        return act("mentorship", { mentor_username: u || undefined, mentor_name: n, purpose: text(v, "purpose") });
      }, (out) => {
        // Worded by what happened: an outside mentor starts at once.
        const m = out as { status?: string; awaiting?: string[] } | null;
        return m?.status === "active" ? "Mentoring started." : `Proposed; waiting for ${(m?.awaiting || []).join(", ") || "everyone to agree"}.`;
      }))}>
        {fam.mentorships.length ? (
          <ul className="plain-list">{fam.mentorships.map((m) => (
            <li key={m.id} aria-label={`Mentoring ${m.purpose}`}>
              <span>
                <strong>{m.mentor}</strong> <span className="muted small">mentoring {m.mentee}</span>
                <span className="block">{m.purpose}</span>
                {m.awaiting.length && m.status === "proposed" ? <span className="muted small block">Waiting for {m.awaiting.join(", ")}</span> : null}
                {m.status === "active" && m.notes ? m.notes.map((n, i) => <span key={i} className="muted small block">{n.by}: {n.text}{n.private ? " (private)" : ""}</span>) : null}
              </span>
              <span className="cluster">
                <Status tone={statusTone(m.status)}>{label(m.status)}</Status>
                {m.status === "proposed" ? (
                  <ActionMenu label={`Respond to ${m.purpose}`} actions={[
                    { label: "Agree", onSelect: () => void run(() => act("mentorship-respond", { id: m.id, response: "accept" }), "Agreed.") },
                    { label: "Decline", destructive: true, onSelect: () => dialog("Decline the mentoring", "Decline", [{ name: "note", label: "Note", type: "textarea", help: "Optional." }],
                      (v) => act("mentorship-respond", { id: m.id, response: "decline", note: text(v, "note") }), "Declined.") },
                  ]} />
                ) : null}
                {m.status === "active" && m.notes !== undefined ? <Button type="button" size="small" variant="quiet" onClick={() => dialog("Add a mentoring note", "Save note", [
                  { name: "text", label: "Note", type: "textarea", required: true },
                  { name: "private", label: "Keep this note to myself", type: "checkbox" },
                ], (v) => act("mentorship-note", { id: m.id, text: text(v, "text"), private: v.private === true }), "Note saved.")}>Add note</Button> : null}
              </span>
            </li>))}</ul>
        ) : <p className="empty-line">None.</p>}
      </Part>

      <Part title="Learning resources" action={small("Add a resource", () => dialog("Add a learning resource", "Save", [
        { name: "title", label: "Title", type: "text", required: true },
        { name: "kind", label: "Type", type: "select", required: true, defaultValue: "book", options: opts(o.resource_kinds) },
        { name: "author", label: "Author", type: "text" },
        { name: "subject", label: "Subject", type: "text" },
        { name: "url", label: "Link", type: "url" },
        { name: "shared_with_family", label: "Share it with the family", type: "checkbox" },
      ], (v) => act("resource", { title: text(v, "title"), kind: text(v, "kind"), author: text(v, "author"), subject: text(v, "subject"), url: text(v, "url"), shared_with_family: v.shared_with_family === true }), "Saved."))}>
        {fam.resources.length ? (
          <ul className="plain-list">{fam.resources.map((r) => (
            <li key={r.id}>
              <span><strong>{r.title}</strong>{r.author ? <span className="muted small"> · {r.author}</span> : null}
                <span className="muted small block">{[label(r.kind), r.subject, r.shared ? "Family" : "Mine", r.collection].filter(Boolean).join(" · ")}</span></span>
            </li>))}</ul>
        ) : <p className="empty-line">None.</p>}
      </Part>

      <Part title="Educational support" action={small("Ask for support", () => dialog("Ask for educational support", "Send request", [
        { name: "category", label: "Kind of support", type: "select", required: true, defaultValue: "books", options: opts(o.assistance_categories) },
        { name: "description", label: "What's needed", type: "textarea", required: true, help: "At least 10 characters." },
        { name: "estimated_cost", label: "Estimated cost", type: "text" },
      ], (v) => {
        if (text(v, "description").length < 10) throw new Error("Describe what's needed in at least 10 characters.");
        return act("assistance", { category: text(v, "category"), description: text(v, "description"), estimated_cost: text(v, "estimated_cost") });
      }, "Request sent to the support coordinators."))}>
        {fam.assistance.length ? (
          <ul className="plain-list">{fam.assistance.map((a) => (
            <li key={a.id} aria-label={`Support ${a.description}`}>
              <span><strong>{a.person}</strong> <span className="muted small">{label(a.category)}</span>
                <span className="block">{a.description}</span>
                {a.finance_reference ? <span className="muted small block">Finance ref {a.finance_reference}</span> : null}</span>
              <span className="cluster">
                <Status tone={statusTone(a.status)}>{label(a.status)}</Status>
                {a.can_coordinate && !["arranged", "declined", "closed"].includes(a.status) ? (
                  <ActionMenu label={`Coordinate ${a.description}`} actions={[
                    { label: "Mark arranged", onSelect: () => dialog("Mark the support arranged", "Mark arranged", [
                      { name: "finance_reference", label: "How it's arranged", type: "text", required: true, help: "A Finance or Welfare reference, or a short description." },
                    ], (v) => act("assistance-coordinate", { id: a.id, status: "arranged", finance_reference: text(v, "finance_reference") }), "Marked arranged.") },
                    { label: "Decline", destructive: true, onSelect: () => dialog("Decline the request", "Decline", [
                      { name: "arrangement", label: "Why not?", type: "textarea", required: true },
                    ], (v) => act("assistance-coordinate", { id: a.id, status: "declined", arrangement: text(v, "arrangement") }), "Declined.") },
                  ]} />
                ) : null}
              </span>
            </li>))}</ul>
        ) : <p className="empty-line">None.</p>}
      </Part>
    </section>
  );
}

export function GradingSystems() {
  const [info, setInfo] = useState<string | null>(null);
  function open() {
    void askForm({
      title: "Add a grading system", submitLabel: "Save",
      fields: [
        { name: "name", label: "Name", type: "text", required: true, placeholder: "For example, State University 4.0" },
        { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "points", options: opts(["percentage", "letter", "points", "classification", "pass_fail", "competency"]) },
        { name: "bands", label: "Bands", type: "textarea", required: true, defaultValue: "A:80-100:4, B:70-79.99:3, C:60-69.99:2, F:0-59.99:0:fail",
          help: "Label:min-max:points, separated by commas. Add :fail to a band that doesn't pass." },
      ],
      onSubmit: async (v) => {
        const bands = text(v, "bands").split(",").map((b) => {
          const [lab, range, pts, fail] = b.trim().split(":");
          const [min, max] = (range || "").split("-");
          return { label: lab, min: min || null, max: max || null, points: pts || null, pass: fail !== "fail" };
        });
        await act("grading-system", { name: text(v, "name"), kind: text(v, "kind"), bands });
        setInfo("Grading system saved.");
      },
    });
  }
  return (
    <div className="cluster edu-grading">
      <Button type="button" variant="secondary" size="small" onClick={open}>Add a grading system</Button>
      {info ? <span role="status" className="muted small">{info}</span> : null}
    </div>
  );
}
