"use client";

/**
 * D15 Stage 2: assistance on a case, emergencies, and your emergency contacts.
 * The server decides who may do what; buttons appear from its can_* flags.
 */
import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { askConfirm, askForm } from "@/components/ui/ask";
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { list, text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { Notice } from "@/components/ui/Notice";
import { Status } from "@/components/ui/Status";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { formatDateTime, formatMoney, formatTime, labelFor, statusTone } from "@/lib/format";
import { RELATIONS, HOME_CURRENCY } from "@/lib/choices";
import { addEach, usePersonNames } from "@/lib/addMany";

const label = (s: string) => labelFor(s);
function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}
function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/welfare${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}
const message = (err: unknown) => (err instanceof Error ? err.message : "Something went wrong");

/** A form dialog whose submit writes; errors stay in the dialog. after() runs once it succeeds. */
function writeDialog(title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>,
  after: () => void, opts?: { destructive?: boolean; intro?: string }) {
  void askForm({
    title, submitLabel, fields, destructive: opts?.destructive, intro: opts?.intro,
    onSubmit: async (v) => {
      await send(v);
      after();
    },
  });
}

// --- assistance ----------------------------------------------------------------------------------

type Assistance = {
  id: string; kind: string; description: string; amount: string | null; currency: string; status: string;
  requested_by: string; approved_by: string | null; decision_reason: string; emergency_route: boolean; emergency_reason: string;
  reviewed_by: string | null; review_note: string; confirmed_by: string | null; payment_id: string | null;
  can_decide: boolean; needs_review: boolean; can_review: boolean; can_manage: boolean; is_beneficiary: boolean;
};
type Fund = { id: string; name: string; personal: boolean; access: { manage: boolean } | null };
type FundDetail = { accounts: { id: string; name: string; balance: string; currency: string; is_active: boolean }[] };

const NEXT_STEP: Record<string, string> = { approved: "prepared", prepared: "dispatched", dispatched: "delivered", delivered: "confirmed" };
const KIND_LABEL: Record<string, string> = { financial: "Money", material: "Goods", service: "A service" };

export function AssistancePanel({ caseId, canManage, emergency, onChange }: { caseId: string; canManage: boolean; emergency: boolean; onChange: () => void }) {
  const [rows, setRows] = useState<Assistance[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setRows(await call<Assistance[]>(`/cases/${caseId}/assistance/`));
      return true;
    } catch (err) {
      setError(message(err));
      return false;
    }
  }, [caseId]);
  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  /** After a write: refresh, or explain that the approver's view of the case has ended (§22). */
  async function settle(done?: string) {
    let stillVisible = false;
    try {
      setRows(await call<Assistance[]>(`/cases/${caseId}/assistance/`));
      stillVisible = true;
    } catch {
      setRows([]);
    }
    setInfo(stillVisible ? done || null : `${done || "Done."} Your access to this case has ended now that you've decided.`);
    if (stillVisible) onChange();
  }
  async function act(fn: () => Promise<unknown>, done?: string) {
    setError(null);
    setInfo(null);
    try {
      await fn();
    } catch (err) {
      setError(message(err));
      return;
    }
    await settle(done);
  }
  function dialog(title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, done?: string | ((v: FormValues) => string), destructive = false) {
    let values: FormValues = {};
    writeDialog(title, submitLabel, fields, (v) => { values = v; return send(v); },
      () => { setError(null); void settle(typeof done === "function" ? done(values) : done); }, { destructive });
  }

  function request() {
    dialog("Request assistance", "Request assistance", [
      { name: "kind", label: "Kind of assistance", type: "select", required: true, defaultValue: "financial", options: Object.entries(KIND_LABEL).map(([value, l]) => ({ value, label: l })) },
      { name: "description", label: "What is needed", type: "textarea", required: true },
      { name: "amount", label: "Amount", type: "money", currency: HOME_CURRENCY, min: 0, step: 0.01, help: "Only for money." },
      ...(emergency ? [
        { name: "emergency", label: "Emergency route: approve now, reviewed later", type: "checkbox" } as FieldSpec,
        { name: "emergency_reason", label: "Why it can't wait", type: "text", help: "Only for the emergency route." } as FieldSpec,
      ] : []),
    ], (v) => {
      const kind = text(v, "kind");
      const urgent = v.emergency === true;
      if (kind === "financial" && !text(v, "amount")) throw new Error("Give the amount of money needed.");
      if (urgent && !text(v, "emergency_reason")) throw new Error("Say why it can't wait.");
      return call(`/cases/${caseId}/assistance/`, "POST", {
        kind, description: text(v, "description"), amount: kind === "financial" ? text(v, "amount") : undefined,
        emergency_reason: urgent ? text(v, "emergency_reason") : undefined,
      });
    }, (v) => (v.emergency === true ? "Approved through the emergency route; an approver will review it." : "Sent for approval."));
  }

  async function pay(a: Assistance) {
    let funds: Fund[] = [];
    try {
      funds = (await apiFetch<Fund[]>("/finance/entities/", ctx())).filter((r) => !r.personal && r.access?.manage);
    } catch {
      funds = [];
    }
    if (!funds.length) {
      setInfo("You don't manage any family fund that could pay this.");
      return;
    }
    void askForm({
      title: "Choose the fund", submitLabel: "Next",
      fields: [{ name: "fund", label: "Fund to pay from", type: "select", required: true, placeholder: "Choose a fund", options: funds.map((f) => ({ value: f.id, label: f.name })) }],
      onSubmit: async (v) => {
        const fund = text(v, "fund");
        const detail = await apiFetch<FundDetail>(`/finance/entities/${fund}/`, ctx());
        const accounts = detail.accounts.filter((x) => x.is_active);
        if (!accounts.length) throw new Error("That fund has no active account.");
        // Open the second step once this dialog has closed.
        setTimeout(() => dialog("Choose the account", "Send to Finance", [
          { name: "account", label: "Account to pay from", type: "select", required: true, placeholder: "Choose an account", options: accounts.map((x) => ({ value: x.id, label: `${x.name} (${formatMoney(x.balance, x.currency)})` })) },
        ], (w) => call(`/assistance/${a.id}/pay/`, "POST", { entity_id: fund, from_account_id: text(w, "account") }),
        "Payment requested in Finance. It needs a fund approver before the money moves."), 0);
      },
    });
  }

  return (
    <section aria-label="Assistance">
      <div className="section-head">
        <h3>Assistance</h3>
        {canManage ? <Button type="button" variant="secondary" size="small" onClick={request}>Request assistance</Button> : null}
      </div>
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {info ? <Notice onDismiss={() => setInfo(null)}>{info}</Notice> : null}
      {rows.length ? (
        <ul className="plain-list">
          {rows.map((a) => {
            const actions: MenuAction[] = [
              { label: "Approve assistance", hidden: !a.can_decide, onSelect: () => act(() => call(`/assistance/${a.id}/decide/`, "POST", { approve: true }), "Approved.") },
              { label: "Review the emergency decision", hidden: !a.can_review, onSelect: () => dialog("Review the emergency decision", "Record review", [
                { name: "note", label: "Was the emergency decision justified?", type: "textarea", required: true },
              ], (v) => call(`/assistance/${a.id}/review/`, "POST", { note: text(v, "note") }), "Review recorded.") },
              { label: "Request payment from a fund", hidden: !(a.kind === "financial" && a.status === "approved" && a.can_manage), onSelect: () => void pay(a) },
              { label: a.status === "delivered" ? "Confirm received" : `Mark ${NEXT_STEP[a.status] || ""}`,
                hidden: !(a.kind !== "financial" && NEXT_STEP[a.status] && (a.can_manage || (a.is_beneficiary && a.status === "delivered"))),
                onSelect: () => act(() => call(`/assistance/${a.id}/advance/`, "POST", {}), `Marked ${NEXT_STEP[a.status]}.`) },
              { label: "Decline", destructive: true, hidden: !a.can_decide, onSelect: () => dialog("Decline the assistance", "Decline", [
                { name: "reason", label: "Why is it declined?", type: "textarea", required: true },
              ], (v) => call(`/assistance/${a.id}/decide/`, "POST", { approve: false, reason: text(v, "reason") }), "Declined.", true) },
              { label: "Cancel", destructive: true, hidden: !(a.can_manage && ["requested", "approved", "prepared", "dispatched"].includes(a.status)), onSelect: () => dialog("Cancel the assistance", "Cancel assistance", [
                { name: "reason", label: "Why cancel it?", type: "textarea", required: true },
              ], (v) => call(`/assistance/${a.id}/cancel/`, "POST", { reason: text(v, "reason") }), "Cancelled.", true) },
            ];
            const meta = [
              `Requested by ${a.requested_by}`,
              a.approved_by ? `Decided by ${a.approved_by}${a.decision_reason ? ` (${a.decision_reason})` : ""}` : null,
              a.reviewed_by ? `Reviewed by ${a.reviewed_by}: ${a.review_note}` : null,
              a.confirmed_by ? `Receipt confirmed by ${a.confirmed_by}` : null,
              a.status === "payment_requested" ? "Waiting for Finance to approve and pay" : null,
            ].filter(Boolean).join(" · ");
            return (
              <li key={a.id} aria-label={`Assistance ${a.description}`}>
                <span>
                  <strong>{a.description}</strong> <span className="muted small">{KIND_LABEL[a.kind] || label(a.kind)}{a.amount ? ` · ${formatMoney(a.amount, a.currency)}` : ""}</span>
                  <span className="muted small block">{meta}</span>
                </span>
                <span className="cluster">
                  {a.emergency_route ? <Status tone="warning">Emergency route</Status> : null}
                  {a.needs_review ? <Status tone="warning">Needs review</Status> : null}
                  <Status tone={statusTone(a.status)}>{label(a.status)}</Status>
                  {actions.some((x) => !x.hidden) ? <ActionMenu label={`Actions for ${a.description}`} actions={actions} /> : null}
                </span>
              </li>
            );
          })}
        </ul>
      ) : <p className="empty-line">No assistance yet.</p>}
    </section>
  );
}

// --- emergencies ---------------------------------------------------------------------------------

type IncidentRow = {
  id: string; reference: string; kind: string; priority: string; status: string; immediate_danger: boolean; created_at: string;
  reporter: string; coordinator: string | null; acknowledged_by: string | null; escalated: boolean;
  affected: { id: string; name: string }[]; case: string | null; can_coordinate: boolean; can_acknowledge: boolean; can_update?: boolean;
};
type Incident = IncidentRow & {
  description: string; location: string; action_taken: string; help_needed: string; resolution: string; resolved_by: string | null;
  responders: { username: string; role: string; task_id: string | null }[];
  updates: { at: string; by: string; kind: string; text: string }[];
};
type Contact = {
  id: string; name: string; username: string | null; relationship: string; phone: string; email: string; purpose: string;
  may_receive_information: boolean; may_make_decisions: boolean; consent_given: boolean; notes: string;
};
const KINDS = ["medical", "accident", "fire", "flood", "missing_person", "safety", "housing", "death", "other"];
const PRIORITIES = ["critical", "high", "elevated", "normal", "low", "info"];
const OPEN = ["reported", "acknowledged", "responding", "stabilised", "recovery"];
const PRIORITY_TONE: Record<string, "danger" | "warning" | "neutral"> = { critical: "danger", high: "danger", elevated: "warning" };

export function Emergencies({ categories, onOpenCount }: { categories: { id: string; name: string }[]; onOpenCount: (n: number) => void }) {
  const [notice, setNotice] = useState("");
  const [rows, setRows] = useState<IncidentRow[]>([]);
  const [canRespond, setCanRespond] = useState(false);
  const [open, setOpen] = useState<Incident | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const d = await call<{ notice: string; can_respond: boolean; incidents: IncidentRow[] }>("/incidents/");
      setNotice(d.notice);
      setRows(d.incidents);
      setCanRespond(d.can_respond);
    } catch (err) {
      setError(message(err));
    }
  }, []);
  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  async function openIncident(id: string) {
    try {
      setOpen(await call<Incident>(`/incidents/${id}/`));
    } catch (err) {
      setError(message(err));
    }
  }
  async function refresh(done?: string) {
    if (done) setInfo(done);
    await load();
    if (open) await openIncident(open.id);
  }
  async function act(fn: () => Promise<unknown>, done?: string) {
    setError(null);
    setInfo(null);
    try {
      await fn();
      await refresh(done);
    } catch (err) {
      setError(message(err));
    }
  }
  function dialog(title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, done?: string, opts?: { destructive?: boolean; intro?: string }) {
    writeDialog(title, submitLabel, fields, send, () => { setError(null); void refresh(done); }, opts);
  }

  function report() {
    writeDialog("Report an emergency", "Send emergency alert", [
      { name: "kind", label: "What happened", type: "select", required: true, defaultValue: "medical", options: KINDS.map((k) => ({ value: k, label: label(k) })) },
      { name: "priority", label: "How urgent", type: "select", required: true, defaultValue: "normal", options: PRIORITIES.map((k) => ({ value: k, label: label(k) })) },
      { name: "location", label: "Where", type: "text" },
      { name: "description", label: "What's going on", type: "textarea" },
      { name: "immediate_danger", label: "Someone is in immediate danger", type: "checkbox" },
      { name: "action_taken", label: "What's been done", type: "text", placeholder: "For example, called 112 at 14:05" },
      { name: "help_needed", label: "Help needed", type: "text" },
      { name: "affected", label: "Who is affected", type: "people", valueKey: "person_id" },
    ], async (v) => {
      const inc = await call<Incident>("/incidents/", "POST", {
        kind: text(v, "kind"), priority: text(v, "priority"), description: text(v, "description"), location: text(v, "location"),
        immediate_danger: v.immediate_danger === true, action_taken: text(v, "action_taken"), help_needed: text(v, "help_needed"),
        affected: list(v, "affected"),
      });
      setOpen(inc);
    }, () => { setError(null); setInfo("Reported. The family's responders have been alerted."); void load(); },
    { intro: "Call emergency services first if anyone is in danger. Give what you know; you can add details later." });
  }

  const active = rows.filter((r) => OPEN.includes(r.status));
  const openCount = active.length;
  useEffect(() => onOpenCount(openCount), [onOpenCount, openCount]);

  return (
    <section className="panel" aria-label="Emergencies" style={{ borderColor: active.length ? "var(--danger)" : undefined }}>
      <div className="section-head">
        <h2>Emergencies</h2>
        <Button type="button" variant="destructive" size="small" onClick={report}>Report an emergency</Button>
      </div>
      <p className="emergency-notice">{notice}</p>
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {info ? <Notice onDismiss={() => setInfo(null)}>{info}</Notice> : null}
      {rows.length ? (
        <ul className="plain-list">
          {rows.map((r) => (
            <li key={r.id} aria-label={`Incident ${r.reference}`}>
              <button type="button" className="row-link" onClick={() => void openIncident(r.id)}>
                <strong>{label(r.kind)}</strong> <span className="muted small">{r.reference}</span>
                <span className="muted small block">
                  {[formatDateTime(r.created_at), r.affected.length ? r.affected.map((p) => p.name).join(", ") : null,
                    r.acknowledged_by ? `Acknowledged by ${r.acknowledged_by}` : "Not yet acknowledged"].filter(Boolean).join(" · ")}
                </span>
              </button>
              <span className="cluster">
                {r.escalated && !r.acknowledged_by ? <Status tone="danger">Unanswered</Status> : null}
                <Status tone={PRIORITY_TONE[r.priority] || "neutral"}>{label(r.priority)}</Status>
                <Status tone={statusTone(r.status)}>{label(r.status)}</Status>
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">{canRespond ? "No emergencies reported." : "No emergencies involving you."}</p>}
      {open ? <IncidentView i={open} categories={categories} act={act} dialog={dialog} onClose={() => setOpen(null)} /> : null}
    </section>
  );
}

type IncidentDialog = (title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, done?: string, opts?: { destructive?: boolean; intro?: string }) => void;

function IncidentView({ i, categories, act, dialog, onClose }: {
  i: Incident; categories: { id: string; name: string }[]; act: (fn: () => Promise<unknown>, done?: string) => void; dialog: IncidentDialog; onClose: () => void;
}) {
  const personName = usePersonNames("username");
  const [contacts, setContacts] = useState<Record<string, Contact[] | string>>({});
  const isOpen = OPEN.includes(i.status);
  const coordinate: MenuAction[] = i.can_coordinate ? [
    ...(isOpen ? ["responding", "stabilised", "recovery"].filter((s) => s !== i.status).map((s): MenuAction => ({
      label: `Move to ${label(s)}`, onSelect: () => act(() => call(`/incidents/${i.id}/status/`, "POST", { status: s })),
    })) : []),
    { label: "Assign a responder", hidden: !isOpen, onSelect: () => dialog("Assign a responder", "Assign responder", [
      { name: "usernames", label: "Responders", type: "people", valueKey: "username", required: true },
      { name: "role", label: "What they should do", type: "text", required: true },
    ], (v) => addEach("usernames", Array.isArray(v.usernames) ? v.usernames : [], personName, (username) => call(`/incidents/${i.id}/assign/`, "POST", { username, role: text(v, "role") })), "Assigned; they've been alerted and given a task.") },
    { label: "Open a welfare case", hidden: !(!i.case && categories.length), onSelect: () => dialog("Open a welfare case", "Open case", [
      { name: "category_id", label: "Kind of need", type: "select", required: true, placeholder: "Choose", options: categories.map((c) => ({ value: c.id, label: c.name })) },
    ], (v) => call(`/incidents/${i.id}/case/`, "POST", { category_id: text(v, "category_id") }), "Welfare case opened for longer-term support.") },
    { label: "Resolve", hidden: !isOpen, onSelect: () => dialog("Resolve the emergency", "Resolve", [
      { name: "confirmation", label: "How was it resolved, and who confirmed it?", type: "textarea", required: true },
    ], (v) => call(`/incidents/${i.id}/resolve/`, "POST", { confirmation: text(v, "confirmation") }), "Resolved.") },
    { label: "Close", hidden: i.status !== "resolved", onSelect: () => dialog("Close the emergency", "Close", [
      { name: "reason", label: "Closing note", type: "textarea", required: true },
    ], (v) => call(`/incidents/${i.id}/close/`, "POST", { reason: text(v, "reason") })) },
    { label: "Reopen", hidden: isOpen, onSelect: () => dialog("Reopen the emergency", "Reopen", [
      { name: "reason", label: "Why reopen it?", type: "textarea", required: true },
    ], (v) => call(`/incidents/${i.id}/reopen/`, "POST", { reason: text(v, "reason") })) },
  ] : [];

  return (
    <article className="incident" aria-label={`Incident detail ${i.reference}`}>
      <div className="section-head">
        <h3>{label(i.kind)} <span className="muted small">{i.reference}</span></h3>
        <span className="cluster">
          <Status tone={PRIORITY_TONE[i.priority] || "neutral"}>{label(i.priority)}</Status>
          <Status tone={statusTone(i.status)}>{label(i.status)}</Status>
          {coordinate.some((x) => !x.hidden) ? <ActionMenu label="Coordinate" actions={coordinate} /> : null}
          <Button type="button" size="small" variant="quiet" onClick={onClose}>Close panel</Button>
        </span>
      </div>
      {i.can_acknowledge ? (
        <div className="decision-bar">
          <span>No one has taken this on yet.</span>
          <Button type="button" size="small" onClick={() => act(() => call(`/incidents/${i.id}/acknowledge/`, "POST"), "Acknowledged. You're coordinating until you hand over.")}>Acknowledge, I&apos;m on it</Button>
        </div>
      ) : null}
      {i.immediate_danger ? <Notice tone="error">Reported as immediate danger.</Notice> : null}
      {i.description ? <p style={{ whiteSpace: "pre-wrap" }}>{i.description}</p> : null}
      <dl className="facts">
        <div><dt>Reported by</dt><dd>{i.reporter}</dd></div>
        {i.location ? <div><dt>Where</dt><dd>{i.location}</dd></div> : null}
        <div><dt>Coordinator</dt><dd>{i.coordinator || "Nobody yet: the first responder or welfare officer to acknowledge it coordinates"}</dd></div>
        {i.action_taken ? <div><dt>Done so far</dt><dd>{i.action_taken}</dd></div> : null}
        {i.help_needed ? <div><dt>Help needed</dt><dd>{i.help_needed}</dd></div> : null}
        {i.case ? <div><dt>Welfare case</dt><dd>{i.case}</dd></div> : null}
        {i.resolution ? <div><dt>Resolution</dt><dd>{i.resolution}{i.resolved_by ? ` (${i.resolved_by})` : ""}</dd></div> : null}
      </dl>

      {i.affected.length ? (
        <>
          <h4 className="sub-head">Affected</h4>
          <ul className="plain-list">
            {i.affected.map((p) => {
              const found = contacts[p.id];
              return (
                <li key={p.id}>
                  <span>
                    <strong>{p.name}</strong>
                    {isOpen && found ? (
                      typeof found === "string" ? <span className="muted small block">{found}</span> : (
                        <span className="block" aria-label={`Emergency contacts of ${p.name}`}>
                          {found.length ? found.map((c) => (
                            <span key={c.id} className="muted small block">
                              {c.name} ({c.relationship || label(c.purpose)}){[c.phone, c.email, c.username ? `@${c.username}` : null].filter(Boolean).map((x) => ` · ${x}`).join("")}
                              {c.may_make_decisions ? " · May make decisions" : ""}
                            </span>
                          )) : <span className="muted small block">No emergency contacts recorded.</span>}
                        </span>
                      )
                    ) : null}
                  </span>
                  {i.can_coordinate && isOpen && !found ? (
                    <Button type="button" size="small" variant="quiet" onClick={() =>
                      void call<Contact[]>(`/incidents/${i.id}/contacts/${p.id}/`)
                        .then((rows) => setContacts((cur) => ({ ...cur, [p.id]: rows })))
                        .catch((err) => setContacts((cur) => ({ ...cur, [p.id]: message(err) })))
                    }>Emergency contacts</Button>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </>
      ) : null}

      {i.responders.length ? (
        <>
          <h4 className="sub-head">Responders</h4>
          <ul className="plain-list">
            {i.responders.map((r) => (
              <li key={r.username}><span><strong>{r.username}</strong> <span className="muted small">{r.role}{r.task_id ? " · Task created" : ""}</span></span></li>
            ))}
          </ul>
        </>
      ) : null}

      <div className="section-head">
        <h4 className="sub-head">Timeline</h4>
        {i.can_update !== false ? <Button type="button" size="small" variant="secondary" onClick={() => dialog("Post an update", "Post update", [
          { name: "text", label: "Update", type: "textarea", required: true },
        ], (v) => call(`/incidents/${i.id}/update/`, "POST", { text: text(v, "text") }), "Update posted.")}>Post an update</Button> : null}
      </div>
      <ol className="timeline" aria-label="Timeline">
        {i.updates.map((u, n) => (
          <li key={n} className="timeline-item">
            <span className="muted small">{formatTime(u.at)} · {u.by}{u.kind !== "update" ? ` · ${label(u.kind)}` : ""}</span>
            <span className="block">{u.text}</span>
          </li>
        ))}
      </ol>
    </article>
  );
}

// --- emergency contacts ---------------------------------------------------------------------------

const PURPOSES = ["primary", "secondary", "medical", "caregiver", "trusted", "local"];

export function EmergencyContacts() {
  const [rows, setRows] = useState<Contact[]>([]);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      setRows(await call<Contact[]>("/emergency-contacts/"));
    } catch (err) {
      setError(message(err));
    }
  }, []);
  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);
  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await load();
    } catch (err) {
      setError(message(err));
    }
  }
  function add() {
    writeDialog("Add an emergency contact", "Add contact", [
      { name: "name", label: "Contact name", type: "text", required: true },
      { name: "relationship", label: "Relationship", type: "select", options: RELATIONS },
      { name: "phone", label: "Phone", type: "tel" },
      { name: "email", label: "Email", type: "email" },
      { name: "username", label: "Their family app account", type: "person", help: "If they use the app." },
      { name: "purpose", label: "Purpose", type: "select", required: true, defaultValue: "primary", options: PURPOSES.map((x) => ({ value: x, label: label(x) })) },
      { name: "may_receive_information", label: "Tell them in an emergency", type: "checkbox", defaultValue: true },
      { name: "may_make_decisions", label: "May make decisions", type: "checkbox" },
      { name: "consent_given", label: "They agreed to be listed", type: "checkbox" },
    ], (v) => {
      if (!(text(v, "phone") || text(v, "email") || text(v, "username"))) throw new Error("Give a phone number, an email or their username.");
      return call("/emergency-contacts/", "POST", {
        name: text(v, "name"), username: text(v, "username"), relationship: text(v, "relationship"), phone: text(v, "phone"), email: text(v, "email"),
        purpose: text(v, "purpose"), may_receive_information: v.may_receive_information === true, may_make_decisions: v.may_make_decisions === true,
        consent_given: v.consent_given === true,
      });
    }, () => { setError(null); void load(); });
  }
  return (
    <section aria-label="Emergency contacts">
      <div className="section-head">
        <h2>My emergency contacts</h2>
        <Button type="button" variant="secondary" size="small" onClick={add}>Add a contact</Button>
      </div>
      <p className="muted small">Only you see these, except that responders can see them while an emergency involving you is open.</p>
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {rows.length ? (
        <ul className="plain-list">
          {rows.map((c) => (
            <li key={c.id}>
              <span>
                <strong>{c.name}</strong> <span className="muted small">{label(c.purpose)}{c.relationship ? ` · ${c.relationship}` : ""}</span>
                <span className="muted small block">{[c.phone, c.email, c.username ? `@${c.username}` : null, c.may_receive_information ? "Told in an emergency" : null, c.may_make_decisions ? "May make decisions" : null].filter(Boolean).join(" · ")}</span>
              </span>
              <span className="cluster">
                {!c.consent_given ? <Status tone="warning">Hasn&apos;t agreed yet</Status> : null}
                <ActionMenu label={`Actions for ${c.name}`} actions={[
                  { label: "Remove", destructive: true, onSelect: () => { void askConfirm(`Remove ${c.name}?`, "Remove contact").then((ok) => { if (ok) void act(() => call(`/emergency-contacts/${c.id}/`, "DELETE")); }); } },
                ]} />
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">None yet. Add someone who should be told if something happens to you.</p>}
    </section>
  );
}
