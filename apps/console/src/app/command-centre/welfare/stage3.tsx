"use client";

/**
 * D15 Stage 3. Sections stay hidden unless the server says this person may see
 * them. Safeguarding is its own desk: it is never drawn on the case list.
 * Notifications and these forms do not repeat a case's situation.
 */
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { apiFetch } from "@/lib/api";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { Notice } from "@/components/ui/Notice";
import { useMembers } from "@/components/ui/PersonPicker";
import { Status } from "@/components/ui/Status";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { labelFor, statusTone } from "@/lib/format";
import { addEach, usePersonNames } from "@/lib/addMany";

export type WelfarePerms = { officer: boolean; approve: boolean; administer: boolean; safeguarding: boolean };
export const NO_PERMS: WelfarePerms = { officer: false, approve: false, administer: false, safeguarding: false };

const label = (s: string) => labelFor(s);
function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}
function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/welfare${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}
const message = (err: unknown) => (err instanceof Error ? err.message : "Something went wrong");

function useLoad<T>(path: string, initial: T): [T, string | null, () => Promise<void>] {
  const [data, setData] = useState<T>(initial);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      setData(await call<T>(path));
      setError(null);
    } catch (err) {
      setError(message(err));
    }
  }, [path]);
  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);
  return [data, error, load];
}

/** A form dialog that writes, then reloads; errors stay in the dialog. */
function writeForm(title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, after: () => unknown, opts?: { destructive?: boolean; intro?: string }) {
  void askForm({
    title, submitLabel, fields, destructive: opts?.destructive, intro: opts?.intro,
    onSubmit: async (v) => {
      await send(v);
      void after();
    },
  });
}

/** A section with its heading, an optional action and a short note. */
function Block({ label: name, title, note, action, error, children }: { label: string; title: string; note?: string; action?: ReactNode; error?: string | null; children: ReactNode }) {
  return (
    <section aria-label={name}>
      <div className="section-head">
        <h3>{title}</h3>
        {action}
      </div>
      {note ? <p className="muted small">{note}</p> : null}
      {error ? <Notice tone="error">{error}</Notice> : null}
      {children}
    </section>
  );
}

type Template = { id: string; name: string; questions: { key: string; prompt: string }[] };
type Assessment = {
  id: string; template: string; status: string; author: string;
  questions?: { key: string; prompt: string }[]; answers?: Record<string, string>;
  corrections?: { id: string; author: string; answers: Record<string, string>; note: string }[];
};
type Decision = { id: string; rule: string; outcome: string; reason: string; decided_by: string; creates_assistance: boolean };
type Rule = { id: string; name: string; description: string; conditions: string };
type Care = {
  id: string; case_reference: string; caregiver: string; recipient: string; schedule: string; tasks: string;
  start: string; end: string | null; status: string; consented_by: string | null;
};
type Support = { id: string; person: string; membership_id: string; kind: string; coordinator: string; notes?: string; case_reference: string };
type Volunteer = { id: string; person: string; username: string | null; roles: string; availability: string; skills: string; status: string };
type Assignment = { id: string; volunteer: string; case_reference: string; role: string; summary_only: boolean };
type Concern = {
  id: string; summary: string; status: string; person: string | null; case_reference: string | null;
  recorded_by: string; closure_note: string; closed_by: string | null; can_close: boolean;
};

const OUTCOMES = [
  { value: "eligible", label: "Eligible for consideration" },
  { value: "ineligible", label: "Not eligible" },
  { value: "insufficient_information", label: "Not enough information yet" },
];

export function CaseStage3({ caseId, officer, confidential }: { caseId: string; officer: boolean; confidential: boolean }) {
  return (
    <>
      <Assessments caseId={caseId} officer={officer} />
      <Eligibility caseId={caseId} officer={officer} />
      <CareOnCase caseId={caseId} />
      {officer ? <Bereavement caseId={caseId} /> : null}
      {officer && !confidential ? <VolunteerAssign caseId={caseId} /> : null}
    </>
  );
}

function Assessments({ caseId, officer }: { caseId: string; officer: boolean }) {
  const [pack, error, load] = useLoad<{ can_write: boolean; can_read_answers: boolean; results: Assessment[] }>(
    `/cases/${caseId}/assessments/`, { can_write: false, can_read_answers: false, results: [] },
  );
  const [templates, setTemplates] = useState<Template[]>([]);
  useEffect(() => {
    if (!officer) return;
    void call<Template[]>("/assessment-templates/").then(setTemplates).catch(() => setTemplates([]));
  }, [officer]);

  function start() {
    void askForm({
      title: "Start an assessment", submitLabel: "Next",
      fields: [{ name: "template", label: "Template", type: "select", required: true, placeholder: "Choose", options: templates.map((t) => ({ value: t.id, label: t.name })) }],
      onSubmit: async (v) => {
        const chosen = templates.find((t) => t.id === text(v, "template"));
        if (!chosen) throw new Error("Choose a template.");
        setTimeout(() => writeForm(chosen.name, "Submit assessment",
          chosen.questions.map((q): FieldSpec => ({ name: q.key, label: q.prompt, type: "textarea" })),
          (w) => {
            const answers: Record<string, string> = {};
            for (const q of chosen.questions) if (text(w, q.key)) answers[q.key] = text(w, q.key);
            return call(`/cases/${caseId}/assessments/`, "POST", { template_id: chosen.id, answers, submit: true });
          }, load, { intro: "A submitted assessment stays as written; later changes are added as corrections." }), 0);
      },
    });
  }

  return (
    <Block label="Assessments" title="Assessment" error={error}
      note="Answers stay with the case team and with the person the case is about. A correction is added; submitted answers stay."
      action={officer && pack.can_write && templates.length ? <Button type="button" variant="secondary" size="small" onClick={start}>Start an assessment</Button> : null}>
      {pack.results.length ? (
        <ul className="plain-list">
          {pack.results.map((row) => (
            <li key={row.id}>
              <span>
                <strong>{row.template}</strong> <span className="muted small">{row.author}</span>
                {pack.can_read_answers && row.answers ? (
                  <dl className="facts answers">
                    {(row.questions || []).map((q) => <div key={q.key}><dt>{q.prompt}</dt><dd>{row.answers?.[q.key] || "Not answered"}</dd></div>)}
                  </dl>
                ) : null}
                {pack.can_read_answers && row.corrections?.length ? row.corrections.map((c) => (
                  <span key={c.id} className="muted small block">Correction by {c.author}{c.note ? ` · ${c.note}` : ""}: {Object.values(c.answers).join("; ")}</span>
                )) : null}
              </span>
              <Status tone={statusTone(row.status)}>{label(row.status)}</Status>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No assessment yet.</p>}
    </Block>
  );
}

function Eligibility({ caseId, officer }: { caseId: string; officer: boolean }) {
  const [pack, error, load] = useLoad<{ can_record: boolean; results: Decision[] }>(
    `/cases/${caseId}/eligibility/`, { can_record: false, results: [] },
  );
  const [rules, setRules] = useState<Rule[]>([]);
  useEffect(() => {
    if (!officer) return;
    void call<Rule[]>("/eligibility-rules/").then(setRules).catch(() => setRules([]));
  }, [officer]);
  return (
    <Block label="Eligibility" title="Eligibility" error={error}
      note="A decision explains whether someone can be considered. It does not create assistance or a payment. “Not enough information” is not a rejection."
      action={pack.can_record ? <Button type="button" variant="secondary" size="small" onClick={() => writeForm("Record an eligibility decision", "Record decision", [
        { name: "rule_id", label: "Rule", type: "select", required: true, placeholder: "Choose", options: rules.map((r) => ({ value: r.id, label: r.name })) },
        { name: "outcome", label: "Outcome", type: "select", required: true, defaultValue: "insufficient_information", options: OUTCOMES },
        { name: "reason", label: "Reason", type: "textarea", required: true },
      ], (v) => call(`/cases/${caseId}/eligibility/`, "POST", { rule_id: text(v, "rule_id"), outcome: text(v, "outcome"), reason: text(v, "reason") }), load)}>Record a decision</Button> : null}>
      {pack.results.length ? (
        <ul className="plain-list">
          {pack.results.map((row) => (
            <li key={row.id}>
              <span><strong>{row.rule}</strong><span className="muted small block">{row.reason} · {row.decided_by}</span></span>
              <Status tone={row.outcome === "eligible" ? "success" : row.outcome === "ineligible" ? "danger" : "warning"}>{OUTCOMES.find((o) => o.value === row.outcome)?.label || label(row.outcome)}</Status>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No eligibility decision yet.</p>}
    </Block>
  );
}

function CareOnCase({ caseId }: { caseId: string }) {
  const [pack, error, load] = useLoad<{ can_arrange: boolean; results: Care[] }>(
    `/cases/${caseId}/care/`, { can_arrange: false, results: [] },
  );
  const [busy, setBusy] = useState<string | null>(null);
  return (
    <Block label="Care" title="Care" error={error || busy}
      note="Care starts only with consent. It does not give the caregiver a login or any permission, and it does not show them the case notes."
      action={pack.can_arrange ? <Button type="button" variant="secondary" size="small" onClick={() => writeForm("Arrange care", "Save care", [
        { name: "caregiver_username", label: "Caregiver", type: "person", required: true },
        { name: "start", label: "Starts", type: "date", required: true },
        { name: "schedule", label: "Schedule", type: "text" },
        { name: "tasks", label: "Care tasks", type: "textarea" },
        { name: "active", label: "Start now", type: "checkbox" },
        { name: "consented_by", label: "Who consented", type: "text", help: "Needed to start now." },
      ], (v) => {
        const active = v.active === true;
        if (active && !text(v, "consented_by")) throw new Error("Say who consented before starting the care.");
        return call(`/cases/${caseId}/care/`, "POST", {
          caregiver_username: text(v, "caregiver_username"), schedule: text(v, "schedule"), tasks: text(v, "tasks"), start: text(v, "start"),
          status: active ? "active" : "proposed", consented_by: active ? text(v, "consented_by") : undefined,
        });
      }, load)}>Arrange care</Button> : null}>
      {pack.results.length ? (
        <ul className="plain-list">
          {pack.results.map((row) => (
            <li key={row.id}>
              <span><strong>{row.caregiver}</strong> <span className="muted small">for {row.recipient}</span>
                <span className="muted small block">{[row.schedule, row.tasks, row.consented_by ? `Consent from ${row.consented_by}` : null].filter(Boolean).join(" · ")}</span></span>
              <span className="cluster">
                <Status tone={statusTone(row.status)}>{label(row.status)}</Status>
                {pack.can_arrange && row.status !== "ended" ? (
                  <Button type="button" size="small" variant="quiet" onClick={() => { setBusy(null); void call(`/cases/${caseId}/care/${row.id}/end/`, "POST", {}).then(load).catch((err) => setBusy(message(err))); }}>End</Button>
                ) : null}
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No care arrangement.</p>}
    </Block>
  );
}

function Bereavement({ caseId }: { caseId: string }) {
  const { members } = useMembers();
  const [pack, error, load] = useLoad<{ can_record: boolean; results: Support[] }>(
    `/cases/${caseId}/bereavement/`, { can_record: false, results: [] },
  );
  return (
    <Block label="Bereavement support" title="Bereavement support" error={error}
      note="Coordination only, for someone already recorded as deceased. This does not record a death or change who the person is. Notes stay with welfare officers on the case."
      action={pack.can_record ? <Button type="button" variant="secondary" size="small" onClick={() => writeForm("Record bereavement support", "Record support", [
        { name: "membership_id", label: "Who died", type: "select", required: true, options: members.filter((m) => m.is_deceased).map((m) => ({ value: m.membership_id, label: m.display_name })), help: "Someone already recorded as deceased." },
        { name: "kind", label: "Kind of support", type: "select", required: true, defaultValue: "practical", options: ["practical", "gathering", "ongoing"].map((k) => ({ value: k, label: label(k) })) },
        { name: "notes", label: "Notes for officers", type: "textarea" },
      ], (v) => call(`/cases/${caseId}/bereavement/`, "POST", { membership_id: text(v, "membership_id"), kind: text(v, "kind"), notes: text(v, "notes") }), load)}>Record support</Button> : null}>
      {pack.results.length ? (
        <ul className="plain-list">
          {pack.results.map((row) => (
            <li key={row.id}>
              <span><strong>{row.person}</strong> <span className="muted small">{label(row.kind)} · coordinator {row.coordinator}</span>
                {row.notes ? <span className="block">{row.notes}</span> : null}</span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No bereavement support on this case.</p>}
    </Block>
  );
}

function VolunteerAssign({ caseId }: { caseId: string }) {
  const [pack, error, load] = useLoad<{ can_assign: boolean; results: Assignment[] }>(
    `/cases/${caseId}/volunteers/`, { can_assign: false, results: [] },
  );
  const [volunteers, setVolunteers] = useState<Volunteer[]>([]);
  useEffect(() => {
    void call<Volunteer[]>("/volunteers/").then((rows) => setVolunteers(rows.filter((v) => v.status === "active"))).catch(() => setVolunteers([]));
  }, []);
  return (
    <Block label="Volunteers on this case" title="Volunteers" error={error}
      note="A volunteer sees the case reference and their role, not the situation. Assigning someone does not approve assistance."
      action={pack.can_assign ? <Button type="button" variant="secondary" size="small" onClick={() => writeForm("Assign a volunteer", "Assign", [
        { name: "volunteer_id", label: "Volunteer", type: "select", required: true, placeholder: "Choose", options: volunteers.map((v) => ({ value: v.id, label: v.person })) },
        { name: "role", label: "Role on this case", type: "text", required: true },
      ], (v) => call(`/cases/${caseId}/volunteers/`, "POST", { volunteer_id: text(v, "volunteer_id"), role: text(v, "role") }), load)}>Assign a volunteer</Button> : null}>
      {pack.results.length ? (
        <ul className="plain-list">
          {pack.results.map((row) => <li key={row.id}><span><strong>{row.volunteer}</strong> <span className="muted small">{row.role} · {row.case_reference}</span></span></li>)}
        </ul>
      ) : <p className="empty-line">No volunteer assigned.</p>}
    </Block>
  );
}

export function MyCare() {
  const [rows, setRows] = useState<Care[] | null>(null);
  useEffect(() => {
    void call<Care[]>("/care-arrangements/").then(setRows).catch(() => setRows([]));
  }, []);
  if (!rows) return null;
  return (
    <section aria-label="Care you provide">
      <h2>Care you provide</h2>
      <p className="muted small">Your tasks and schedule. Case notes are not included.</p>
      {rows.length ? (
        <ul className="plain-list">
          {rows.map((row) => (
            <li key={row.id}>
              <span><strong>{row.case_reference}</strong> <span className="muted small">for {row.recipient}</span>
                <span className="block">{row.tasks || row.schedule}</span></span>
              <Status tone={statusTone(row.status)}>{label(row.status)}</Status>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">You aren&apos;t providing care on any case.</p>}
    </section>
  );
}

export function OfficerDesk() {
  const personName = usePersonNames("username");
  const [templates,, loadTemplates] = useLoad<Template[]>("/assessment-templates/", []);
  const [rules,, loadRules] = useLoad<Rule[]>("/eligibility-rules/", []);
  const [volunteers,, loadVolunteers] = useLoad<Volunteer[]>("/volunteers/", []);

  return (
    <section aria-label="Welfare officer tools">
      <h2>Officer tools</h2>
      <Block label="Assessment templates" title="Assessment templates"
        action={<Button type="button" variant="secondary" size="small" onClick={() => writeForm("Add an assessment template", "Add template", [
          { name: "name", label: "Name", type: "text", required: true },
          { name: "key", label: "Question key", type: "text", required: true, help: "A short identifier, for example housing." },
          { name: "prompt", label: "Question", type: "text", required: true },
        ], (v) => call("/assessment-templates/", "POST", { name: text(v, "name"), questions: [{ key: text(v, "key"), prompt: text(v, "prompt") }] }), loadTemplates)}>Add a template</Button>}>
        {templates.length ? (
          <ul className="plain-list">{templates.map((row) => <li key={row.id}><span><strong>{row.name}</strong> <span className="muted small">{row.questions.length} {row.questions.length === 1 ? "question" : "questions"}</span></span></li>)}</ul>
        ) : <p className="empty-line">No templates yet.</p>}
      </Block>

      <Block label="Eligibility rules" title="Eligibility rules" note="Write the rule in your own words. The register does not decline anyone from this text."
        action={<Button type="button" variant="secondary" size="small" onClick={() => writeForm("Add an eligibility rule", "Add rule", [
          { name: "name", label: "Name", type: "text", required: true },
          { name: "conditions", label: "Conditions", type: "textarea", required: true },
        ], (v) => call("/eligibility-rules/", "POST", { name: text(v, "name"), description: "", conditions: text(v, "conditions") }), loadRules)}>Add a rule</Button>}>
        {rules.length ? (
          <ul className="plain-list">{rules.map((row) => <li key={row.id}><span><strong>{row.name}</strong><span className="muted small block">{row.conditions}</span></span></li>)}</ul>
        ) : <p className="empty-line">No rules yet.</p>}
      </Block>

      <Block label="Volunteers" title="Volunteers"
        action={<Button type="button" variant="secondary" size="small" onClick={() => writeForm("Add a volunteer", "Add volunteer", [
          { name: "usernames", label: "Volunteers", type: "people", valueKey: "username", required: true, taken: volunteers.map((x) => x.username || "").filter(Boolean) },
          { name: "roles", label: "Roles", type: "text" },
          { name: "availability", label: "Availability", type: "text" },
          { name: "skills", label: "Skills", type: "text", placeholder: "For example, driving, cooking" },
        ], (v) => addEach("usernames", Array.isArray(v.usernames) ? v.usernames : [], personName, (username) => call("/volunteers/", "POST", { username, roles: text(v, "roles"), availability: text(v, "availability"), skills: text(v, "skills") })), loadVolunteers)}>Add a volunteer</Button>}>
        {volunteers.length ? (
          <ul className="plain-list">
            {volunteers.map((row) => (
              <li key={row.id}>
                <span><strong>{row.person}</strong><span className="muted small block">{[row.roles, row.availability].filter(Boolean).join(" · ")}</span></span>
                <Status tone={statusTone(row.status)}>{label(row.status)}</Status>
              </li>
            ))}
          </ul>
        ) : <p className="empty-line">No volunteers yet.</p>}
      </Block>
    </section>
  );
}

export function SafeguardingDesk() {
  const [rows, error, load] = useLoad<Concern[]>("/safeguarding/", []);
  return (
    <section aria-label="Safeguarding">
      <div className="section-head">
        <h2>Safeguarding</h2>
        <Button type="button" variant="secondary" size="small" onClick={() => writeForm("Record a safeguarding concern", "Record concern", [
          { name: "summary", label: "What was reported", type: "textarea", required: true },
          { name: "person", label: "Who it is about", type: "person", required: true },
        ], (v) => call("/safeguarding/", "POST", { summary: text(v, "summary"), person_username: text(v, "person") || undefined }), load,
        { intro: "The subject is not notified." })}>Record a concern</Button>
      </div>
      <p className="muted small">Restricted. Only people with safeguarding access, and the person who recorded it, can see a concern. The subject is not notified. Closing needs a note from a second person.</p>
      {error ? <Notice tone="error">{error}</Notice> : null}
      {rows.length ? (
        <ul className="plain-list">
          {rows.map((row) => (
            <li key={row.id}>
              <span>{row.summary}
                <span className="muted small block">{[`Recorded by ${row.recorded_by}`, row.person ? `About ${row.person}` : null, row.closed_by ? `Closed by ${row.closed_by}` : null].filter(Boolean).join(" · ")}</span></span>
              <span className="cluster">
                <Status tone={statusTone(row.status)}>{label(row.status)}</Status>
                {row.can_close ? <Button type="button" size="small" variant="quiet" onClick={() => writeForm("Close the concern", "Close", [
                  { name: "note", label: "Closing note", type: "textarea", required: true },
                ], (v) => call(`/safeguarding/${row.id}/close/`, "POST", { note: text(v, "note") }), load)}>Close</Button> : null}
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No concerns you can see.</p>}
    </section>
  );
}
