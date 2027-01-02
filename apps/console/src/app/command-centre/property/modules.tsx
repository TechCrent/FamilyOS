"use client";

/** The property page's modules: tenancies, upkeep, inspections, contractors, valuations, insurance, utilities, farm and access. */
import { useEffect, useState, type ReactNode } from "react";
import { askForm } from "@/components/ui/ask";
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { Status } from "@/components/ui/Status";
import { formatDate, labelFor, priorityLabel, statusTone } from "@/lib/format";
import { CURRENCIES, HOME_CURRENCY, METER_UNITS } from "@/lib/choices";
import { today } from "@/lib/dates";
import { apiFetch } from "@/lib/api";
import { getUsername } from "@/lib/session";
import { partNames } from "@/lib/propertyParts";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { addEach, usePersonNames } from "@/lib/addMany";
import { useMoneyEye } from "./propertyMoney";
import { type Tenancy, type Detail, call, ctx, CATEGORIES, type Post, type Act } from "./types";



export function Tenancies({ p, act, post }: { p: Detail; act: Act; post: Post }) {
  const { show, eye } = useMoneyEye((p.tenancies || []).length > 0);
  const [fund, setFund] = useState({ entity_id: "", from_account_id: "" });
  const [entities, setEntities] = useState<{ id: string; name: string }[] | null>(null);
  const [accounts, setAccounts] = useState<{ id: string; name: string }[] | null>(null);
  const [allCharges, setAllCharges] = useState<Record<string, boolean>>({});
  const tenants = p.my_access.includes("tenants") || p.my_access.includes("owner");
  const finance = p.my_access.includes("finance") || p.my_access.includes("owner");
  useEffect(() => {
    if (!finance) return;
    apiFetch<{ id: string; name: string }[]>("/finance/entities/", ctx()).then((rows) => setEntities(Array.isArray(rows) ? rows : null)).catch(() => setEntities(null));
  }, [finance]);
  useEffect(() => {
    if (!fund.entity_id) return;
    apiFetch<{ accounts?: { id: string; name: string }[] }>(`/finance/entities/${fund.entity_id}/`, ctx())
      .then((detail) => setAccounts(Array.isArray(detail.accounts) ? detail.accounts : null))
      .catch(() => setAccounts(null));
  }, [fund.entity_id]);

  function addTenancy() {
    moduleDialog(act, "Add a tenancy", "Add tenancy", [
      { name: "tenant_name", label: "Tenant", type: "text", required: true },
      { name: "rent_amount", label: "Rent", type: "money", currency: p.currency || HOME_CURRENCY, required: true, min: 0, step: 0.01 },
      { name: "frequency", label: "Every", type: "select", required: true, defaultValue: "monthly", options: ["weekly", "monthly", "quarterly", "half_yearly", "annual", "upfront"].map((x) => ({ value: x, label: labelFor(x) })) },
      { name: "starts_on", label: "Starts", type: "date", required: true, defaultValue: new Date().toISOString().slice(0, 10) },
      { name: "deposit_amount", label: "Deposit", type: "money", currency: p.currency || HOME_CURRENCY, min: 0, step: 0.01 },
    ], (v) => call(`/${p.id}/tenancies/`, "POST", {
      tenant_name: text(v, "tenant_name"), rent_amount: text(v, "rent_amount"), frequency: text(v, "frequency"), starts_on: text(v, "starts_on"), deposit_amount: text(v, "deposit_amount"),
    }), "Tenancy drafted.", "It starts once you start it from the tenancy.");
  }

  function recordPayment(t: Tenancy) {
    moduleDialog(act, `Record a payment from ${t.tenant_name}`, "Record payment", [
      { name: "amount", label: "Amount received", type: "money", currency: t.currency, required: true, min: 0, step: 0.01 },
      { name: "reference", label: "Reference", type: "text", help: "Receipt or transaction number." },
      { name: "paid_on", label: "Received on", type: "date", required: true, defaultValue: today(), max: today() },
    ], (v) => post(`tenancies/${t.id}/payment/`, { amount: text(v, "amount"), reference: text(v, "reference"), paid_on: text(v, "paid_on") || today() }),
    "Payment recorded; someone else verifies it.", "Someone else verifies it before it counts as paid.");
  }

  function endTenancy(t: Tenancy) {
    moduleDialog(act, `End the tenancy of ${t.tenant_name}`, "End tenancy", [
      { name: "note", label: "Move-out inspection and handover notes", type: "textarea", required: true },
      { name: "deposit_returned", label: "Deposit returned", type: "money", currency: t.currency, min: 0, step: 0.01, defaultValue: "0" },
    ], (v) => post(`tenancies/${t.id}/end/`, { note: text(v, "note"), deposit_returned: text(v, "deposit_returned") || "0" }), "Tenancy ended.");
  }

  return (
    <section aria-label="Tenancies">
      <h3>Tenancies</h3>
      <ModuleHead action={tenants ? <Button type="button" variant="secondary" size="small" onClick={addTenancy}>Add a tenancy</Button> : null} />
      {finance ? (
        <div className="filters fund-picker" aria-label="Fund for charge payments">
          {entities ? (
            <SearchSelect aria-label="Finance workspace to pay from" value={fund.entity_id} onChange={(e) => setFund({ entity_id: e.target.value, from_account_id: "" })}>
              <option value="">Pay charges from which workspace?</option>
              {entities.map((entity) => <option key={entity.id} value={entity.id}>{entity.name}</option>)}
            </SearchSelect>
          ) : <input aria-label="Finance entity id" placeholder="Finance entity id" value={fund.entity_id} onChange={(e) => setFund((c) => ({ ...c, entity_id: e.target.value }))} />}
          {accounts ? (
            <SearchSelect aria-label="Finance account" value={fund.from_account_id} onChange={(e) => setFund((c) => ({ ...c, from_account_id: e.target.value }))}>
              <option value="">Which account?</option>
              {accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
            </SearchSelect>
          ) : <input aria-label="Finance account id" placeholder="Finance account id" value={fund.from_account_id} onChange={(e) => setFund((c) => ({ ...c, from_account_id: e.target.value }))} />}
          <a className="link small" href="/command-centre/finance">Open Finance</a>
          <span className="muted small">Requesting payment does not mark the charge paid.</span>
        </div>
      ) : null}
      {eye ? <p className="cluster">{eye}</p> : null}
      {(p.tenancies || []).length ? (
        <div className="tenancies">
          {(p.tenancies || []).map((t) => (
            <article key={t.id} className="tenancy" aria-label={`Tenancy ${t.tenant_name}`}>
              <div className="section-head">
                <h4 className="tenancy-name">{t.tenant_name} <span className="muted small">{show(t.rent_amount, t.currency)} {labelFor(t.frequency).toLowerCase()}</span></h4>
                <span className="cluster">
                  <Status tone={statusTone(t.status)}>{labelFor(t.status)}</Status>
                  {tenants ? (
                    <ActionMenu
                      label={`Actions for ${t.tenant_name}`}
                      actions={[
                        { label: "Start tenancy", hidden: t.status !== "draft", onSelect: () => act(() => post(`tenancies/${t.id}/activate/`), "Tenancy started.") },
                        { label: "Record a payment", hidden: !["active", "notice"].includes(t.status), onSelect: () => recordPayment(t) },
                        { label: "End tenancy", destructive: true, hidden: t.operated || !["active", "notice"].includes(t.status), onSelect: () => endTenancy(t) },
                      ]}
                    />
                  ) : null}
                </span>
              </div>
              <dl className="tenancy-figures">
                <div><dt>Due so far</dt><dd className="num">{show(t.statement.due_to_date, t.currency)}</dd></div>
                <div><dt>Paid (verified)</dt><dd className="num">{show(t.statement.paid_verified, t.currency)}</dd></div>
                <div><dt>Arrears</dt><dd className="num">{show(t.statement.arrears, t.currency)}</dd></div>
                {t.statement.awaiting_verification !== "0.00" ? <div><dt>Awaiting verification</dt><dd className="num">{show(t.statement.awaiting_verification, t.currency)}</dd></div> : null}
              </dl>
              {(t.charges || []).length ? (
                <ul className="plain-list">
                  {(allCharges[t.id] ? (t.charges || []) : (t.charges || []).slice(-3)).map((c) => (
                    <li key={c.id}>
                      <span>Charge due {formatDate(c.due_on)} <span className="muted small">{show(c.amount, t.currency)}</span></span>
                      <span className="cluster">
                        <Status tone={c.waived ? "neutral" : statusTone(c.status)}>{c.waived ? "Waived" : labelFor(c.status)}</Status>
                        {finance && !c.waived && c.status === "unpaid" ? (
                          <Button type="button" size="small" variant="quiet" disabled={!fund.entity_id.trim() || !fund.from_account_id.trim()}
                            onClick={() => act(() => post(`charges/${c.id}/request_payment/`, fund), "Asked Finance to pay this charge. It stays unpaid until Finance settles it.")}>Request payment</Button>
                        ) : null}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : null}
              {(t.charges || []).length > 3 ? (
                <Button type="button" size="small" variant="quiet" onClick={() => setAllCharges((c) => ({ ...c, [t.id]: !c[t.id] }))}>
                  {allCharges[t.id] ? "Show the latest charges" : `Show all ${(t.charges || []).length} charges`}
                </Button>
              ) : null}
              {t.payments.length ? (
                <ul className="plain-list">
                  {t.payments.map((pay) => (
                    <li key={pay.id}>
                      <span>Payment {formatDate(pay.paid_on)} <span className="muted small">{show(pay.amount, t.currency)} · {labelFor(pay.kind)}{pay.reference ? ` · ${pay.reference}` : ""}{pay.recorded_by ? ` · by ${pay.recorded_by}` : ""}</span></span>
                      <span className="cluster">
                        <Status tone={statusTone(pay.status)}>{labelFor(pay.status)}</Status>
                        {(pay.allowed ? pay.allowed.includes("accept") : pay.status === "recorded" && pay.recorded_by !== getUsername()) ? <Button type="button" size="small" variant="quiet" onClick={() => act(() => post(`payments/${pay.id}/verify/`, { accept: true }), "Payment verified.")}>Verify</Button> : null}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : null}
            </article>
          ))}
        </div>
      ) : <p className="empty-line">No tenancies.</p>}
    </section>
  );
}

export function Maintenance({ p, act, post, can }: { p: Detail; act: Act; post: Post; can: (a: string) => boolean }) {
  const { show, eye } = useMoneyEye(Boolean(p.maintenance_limit) || (p.maintenance || []).some((r) => r.estimated_cost || r.approved_cost || r.actual_cost));
  const manager = can("maintenance");
  const cur = p.currency || "";
  const me = getUsername();

  /** A dialog whose submit posts; errors stay in the dialog, success refreshes the record. */
  function dialog(title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, done?: string, destructive = false) {
    void askForm({
      title, submitLabel, destructive, fields,
      onSubmit: async (v) => {
        const out = await send(v);
        act(async () => out, done);
      },
    });
  }

  function report() {
    dialog("Report a problem", "Report", [
      { name: "category", label: "Problem", type: "select", required: true, defaultValue: "plumbing", options: CATEGORIES.map((c) => ({ value: c, label: labelFor(c) })) },
      { name: "priority", label: "Priority", type: "select", required: true, defaultValue: "normal", options: ["emergency", "urgent", "normal", "low"].map((c) => ({ value: c, label: priorityLabel(c) })) },
      { name: "description", label: "What's wrong", type: "textarea", required: true },
    ], (v) => call(`/${p.id}/maintenance/`, "POST", { category: text(v, "category"), description: text(v, "description"), priority: text(v, "priority") }), "Reported.");
  }

  return (
    <section aria-label="Maintenance">
      <h3>Maintenance</h3>
      <div className="section-head">
        {p.maintenance_limit ? <p className="muted small">Managers approve up to {show(p.maintenance_limit, cur)}; above that needs the owner&apos;s authority.</p> : <span />}
        <span className="cluster">
          {eye}
          {p.review_status === "approved" ? <Button type="button" variant="secondary" size="small" onClick={report}>Report a problem</Button> : null}
        </span>
      </div>
      {(p.maintenance || []).length ? (
        <ul className="plain-list maint-list">
          {(p.maintenance || []).map((r) => {
            const actions: MenuAction[] = manager ? [
              {
                label: "Price and send for approval", hidden: !["reported", "rejected"].includes(r.status),
                onSelect: () => dialog("Price the work", "Send for approval", [
                  { name: "estimated_cost", label: "Estimated cost", type: "money", currency: cur, required: true, min: 0, step: 0.01 },
                  { name: "contractor_name", label: "Contractor", type: "text" },
                ], (v) => post(`maintenance/${r.id}/plan/`, { estimated_cost: text(v, "estimated_cost"), contractor_name: text(v, "contractor_name") }), "Sent for approval."),
              },
              { label: "Approve work", hidden: r.allowed ? !r.allowed.includes("approve") : r.status !== "awaiting_approval" || [r.reported_by, r.manager].includes(me), onSelect: () => act(() => post(`maintenance/${r.id}/approve/`), "Approved.") },
              {
                label: "Start as emergency", hidden: !(r.priority === "emergency" && ["reported", "awaiting_approval"].includes(r.status)),
                onSelect: () => dialog("Start as emergency work", "Start now", [
                  { name: "reason", label: "Why can't it wait?", type: "textarea", required: true },
                  { name: "cost_limit", label: "Spending cap", type: "money", currency: cur, required: true, min: 0, step: 0.01 },
                ], (v) => post(`maintenance/${r.id}/emergency/`, { reason: text(v, "reason"), cost_limit: text(v, "cost_limit") }), "Emergency work started; the owner will review it."),
              },
              {
                label: "Review emergency", hidden: !(r.needs_emergency_review && can("owner")) || r.approved_by === me,
                onSelect: () => dialog("Review the emergency", "Record review", [{ name: "note", label: "Was the emergency justified?", type: "textarea", required: true }],
                  (v) => post(`maintenance/${r.id}/review/`, { note: text(v, "note") })),
              },
              { label: "Mark started", hidden: r.status !== "approved", onSelect: () => act(() => post(`maintenance/${r.id}/start/`), "Work started.") },
              {
                label: "Mark complete", hidden: !["approved", "in_progress"].includes(r.status),
                onSelect: () => dialog("Mark the work complete", "Mark complete", [
                  { name: "note", label: "What was done?", type: "textarea", required: true },
                  { name: "actual_cost", label: "Actual cost", type: "money", currency: cur, required: true, min: 0, step: 0.01 },
                ], (v) => post(`maintenance/${r.id}/complete/`, { note: text(v, "note"), actual_cost: text(v, "actual_cost") }), "Marked complete; someone else verifies it."),
              },
              { label: "Verify work", hidden: r.allowed ? !r.allowed.includes("verify") : r.status !== "completed" || [...(r.history || [])].reverse().find((h) => h.action === "complete")?.by === me, onSelect: () => act(() => post(`maintenance/${r.id}/verify/`), "Verified and closed.") },
              {
                label: "Reject", destructive: true, hidden: r.allowed ? !r.allowed.includes("reject") : r.status !== "awaiting_approval",
                onSelect: () => dialog("Reject the work", "Reject", [{ name: "note", label: "Why reject it?", type: "textarea", required: true }],
                  (v) => post(`maintenance/${r.id}/reject/`, { note: text(v, "note") }), "Work rejected.", true),
              },
            ] : [];
            const costs = [
              r.estimated_cost ? `Estimate ${show(r.estimated_cost, r.currency)}` : null,
              r.approved_cost ? `Approved ${show(r.approved_cost, r.currency)} by ${r.approved_by} (${r.approval_level})` : null,
              r.actual_cost ? `Actual ${show(r.actual_cost, r.currency)}` : null,
            ].filter(Boolean);
            return (
              <li key={r.id} aria-label={`Maintenance ${r.reference}`}>
                <span>
                  <strong>{r.category_label}</strong> {r.description}
                  <span className="muted small block">
                    {[r.reference, r.reported_by ? `Reported by ${r.reported_by}` : null, r.contractor || null, ...costs].filter(Boolean).join(" · ")}
                  </span>
                </span>
                <span className="cluster">
                  {r.priority !== "normal" ? <Status tone={r.priority === "emergency" ? "danger" : r.priority === "urgent" ? "warning" : "neutral"}>{labelFor(r.priority)}</Status> : null}
                  {r.needs_emergency_review ? <Status tone="warning">Needs review</Status> : null}
                  <Status tone={statusTone(r.status)}>{r.status_label}</Status>
                  {actions.some((a) => !a.hidden) ? <ActionMenu label={`Actions for ${r.reference}`} actions={actions} /> : null}
                </span>
              </li>
            );
          })}
        </ul>
      ) : <p className="empty-line">No maintenance requests.</p>}
    </section>
  );
}

/** Opens a form dialog whose submit posts; errors stay in the dialog, success refreshes the record. */
function moduleDialog(act: Act, title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, done?: string, intro?: string) {
  void askForm({
    title, submitLabel, fields, intro,
    onSubmit: async (v) => {
      const out = await send(v);
      act(async () => out, done);
    },
  });
}

function ModuleHead({ note, action }: { note?: string; action?: ReactNode }) {
  if (!note && !action) return null;
  return (
    <div className="section-head">
      {note ? <p className="muted small">{note}</p> : <span />}
      {action}
    </div>
  );
}

export function Inspections({ p, act, post, can }: { p: Detail; act: Act; post: Post; can: (a: string) => boolean }) {
  const engaged = Array.from(new Map((p.engagements || []).map((e) => [e.contractor_id, e.contractor])).entries());
  function schedule() {
    moduleDialog(act, "Schedule an inspection", "Schedule", [
      { name: "purpose", label: "Purpose", type: "text", required: true },
      { name: "timing", label: "Kind", type: "select", required: true, defaultValue: "one_off", options: [{ value: "one_off", label: "One-off" }, { value: "scheduled", label: "Scheduled" }] },
      { name: "scheduled_on", label: "Date", type: "date" },
      engaged.length
        ? { name: "contractor_id", label: "Contractor", type: "select", placeholder: "No contractor", options: engaged.map(([id, name]) => ({ value: id, label: name })) }
        : { name: "contractor_id", label: "Contractor ID", type: "text", help: "Optional. Engage a contractor first to choose them by name." },
    ], (v) => post("inspections/", { purpose: text(v, "purpose"), timing: text(v, "timing"), scheduled_on: text(v, "scheduled_on") || null, contractor_id: text(v, "contractor_id") || null }), "Inspection scheduled.");
  }
  return (
    <section aria-label="Inspections">
      <h3>Inspections</h3>
      <ModuleHead action={can("inspections") ? <Button type="button" variant="secondary" size="small" onClick={schedule}>Schedule an inspection</Button> : null} />
      {(p.inspections || []).length ? (
        <ul className="plain-list">
          {(p.inspections || []).map((i) => (
            <li key={i.id}>
              <span>
                <strong>{i.purpose}</strong>
                <span className="muted small block">{[labelFor(i.timing), i.scheduled_on ? formatDate(i.scheduled_on) : null, i.contractor ? `About ${i.contractor}` : null, i.completed_by ? `Completed by ${i.completed_by}` : null].filter(Boolean).join(" · ")}</span>
                {i.findings ? <span className="block">{i.findings}</span> : null}
              </span>
              <span className="cluster">
                <Status tone={statusTone(i.status)}>{labelFor(i.status)}</Status>
                <ActionMenu
                  label={`Actions for ${i.purpose}`}
                  actions={[
                    { label: "Start", hidden: !(can("inspections") && i.status === "scheduled"), onSelect: () => act(() => post(`inspections/${i.id}/start/`), "Inspection started.") },
                    {
                      label: "Record findings", hidden: i.status !== "in_progress",
                      onSelect: () => moduleDialog(act, "Record findings", "Complete", [{ name: "findings", label: "What you found", type: "textarea", required: true }],
                        (v) => post(`inspections/${i.id}/complete/`, { findings: text(v, "findings") }), "Inspection recorded."),
                    },
                    {
                      label: "Cancel", destructive: true, hidden: !(can("inspections") && (i.status === "scheduled" || i.status === "in_progress")),
                      onSelect: () => moduleDialog(act, "Cancel the inspection", "Cancel inspection", [{ name: "why", label: "Why cancel it?", type: "textarea", required: true }],
                        (v) => post(`inspections/${i.id}/cancel/`, { findings: text(v, "why") }), "Inspection cancelled."),
                    },
                  ]}
                />
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No inspections.</p>}
    </section>
  );
}

export function Contractors({ p, act, can }: { p: Detail; act: Act; can: (a: string) => boolean }) {
  function engage() {
    moduleDialog(act, "Engage a contractor", "Engage", [
      { name: "name", label: "Name", type: "text", required: true },
      { name: "trade", label: "Trade", type: "text", required: true },
      { name: "contact_reference", label: "Contact reference", type: "text" },
      { name: "scope", label: "Scope of work", type: "textarea", required: true },
      { name: "starts_on", label: "Starts", type: "date", required: true, defaultValue: new Date().toISOString().slice(0, 10) },
      { name: "ends_on", label: "Ends", type: "date" },
    ], async (v) => {
      const created = await call<{ id: string }>("/contractors/", "POST", { name: text(v, "name"), trade: text(v, "trade"), contact_reference: text(v, "contact_reference") });
      return call(`/${p.id}/engagements/`, "POST", { contractor_id: created.id, scope: text(v, "scope"), starts_on: text(v, "starts_on"), ends_on: text(v, "ends_on") || null });
    }, "Contractor engaged.");
  }
  return (
    <section aria-label="Contractors">
      <h3>Contractors</h3>
      <ModuleHead action={can("maintenance") || can("inspections") ? <Button type="button" variant="secondary" size="small" onClick={engage}>Engage a contractor</Button> : null} />
      {(p.engagements || []).length ? (
        <ul className="plain-list">
          {(p.engagements || []).map((e) => (
            <li key={e.id}>
              <span>
                <strong>{e.contractor}</strong> <span className="muted small">{e.trade}</span>
                <span className="muted small block">{e.scope} · {formatDate(e.starts_on)}{e.ends_on ? ` to ${formatDate(e.ends_on)}` : ""}</span>
              </span>
              <Status tone={statusTone(e.status)}>{labelFor(e.status)}</Status>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No engagements on this property.</p>}
    </section>
  );
}

export function Valuations({ p, act, post, can }: { p: Detail; act: Act; post: Post; can: (a: string) => boolean }) {
  const { show, eye } = useMoneyEye((p.valuations || []).length > 0);
  function record() {
    moduleDialog(act, "Record a valuation", "Record valuation", [
      { name: "amount", label: "Amount", type: "money", required: true, min: 0, step: 0.01 },
      { name: "currency", label: "Currency", type: "select", required: true, defaultValue: HOME_CURRENCY, options: CURRENCIES },
      { name: "as_of", label: "As of", type: "date", required: true, defaultValue: new Date().toISOString().slice(0, 10) },
      { name: "valued_by", label: "Valued by", type: "text", required: true },
      { name: "basis", label: "Basis", type: "textarea", required: true },
    ], (v) => post("valuations/", { amount: text(v, "amount"), as_of: text(v, "as_of"), basis: text(v, "basis"), valued_by: text(v, "valued_by"), currency: text(v, "currency") }), "Valuation recorded.");
  }
  return (
    <section aria-label="Valuations">
      <h3>Valuations</h3>
      <ModuleHead note="A valuation is an opinion. It does not sell the property or change who owns it." action={can("edit") || can("finance") ? <Button type="button" variant="secondary" size="small" onClick={record}>Record a valuation</Button> : null} />
      {eye ? <p className="cluster">{eye}</p> : null}
      {(p.valuations || []).length ? (
        <ul className="ledger">
          {(p.valuations || []).map((v) => (
            <li key={v.id}>
              <span className="ledger-main">
                <span className="ledger-title">{v.valued_by}</span>
                <span className="ledger-meta">As of {formatDate(v.as_of)} · {v.basis}</span>
              </span>
              <span className="ledger-amount num">{show(v.amount, v.currency)}</span>
              <span />
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No valuations.</p>}
    </section>
  );
}

export function Insurance({ p, act, post, can }: { p: Detail; act: Act; post: Post; can: (a: string) => boolean }) {
  function record() {
    moduleDialog(act, "Record a policy", "Record policy", [
      { name: "provider_name", label: "Insurer", type: "text", required: true },
      { name: "policy_reference", label: "Policy reference", type: "text", required: true },
      { name: "cover", label: "Cover", type: "text", required: true },
      { name: "starts_on", label: "Starts", type: "date", required: true },
      { name: "ends_on", label: "Ends", type: "date", required: true },
      { name: "premium_reference", label: "Premium reference", type: "text" },
    ], (v) => post("insurance/", {
      provider_name: text(v, "provider_name"), policy_reference: text(v, "policy_reference"), cover: text(v, "cover"),
      starts_on: text(v, "starts_on"), ends_on: text(v, "ends_on"), premium_reference: text(v, "premium_reference"),
    }), "Policy recorded.");
  }
  return (
    <section aria-label="Insurance">
      <h3>Insurance</h3>
      <ModuleHead note="A reminder that cover is ending is not proof it was renewed." action={can("edit") || can("finance") ? <Button type="button" variant="secondary" size="small" onClick={record}>Record a policy</Button> : null} />
      {(p.policies || []).length ? (
        <ul className="plain-list">
          {(p.policies || []).map((x) => (
            <li key={x.id}>
              <span>
                <strong>{x.provider_name}</strong> <span className="muted small">{x.policy_reference}</span>
                <span className="muted small block">{x.cover}{x.premium_reference ? ` · Premium ref ${x.premium_reference}` : ""}{x.last_reminded_on ? ` · Reminded ${formatDate(x.last_reminded_on)}` : ""}</span>
              </span>
              <span className="muted small">{x.starts_on ? formatDate(x.starts_on) : "Start unknown"} to {x.ends_on ? formatDate(x.ends_on) : "no end date"}</span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No policies.</p>}
    </section>
  );
}

export function Utilities({ p, act, post, can }: { p: Detail; act: Act; post: Post; can: (a: string) => boolean }) {
  const editor = can("edit") || can("finance");
  function add() {
    moduleDialog(act, "Add a utility account", "Add utility", [
      { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "electricity", options: ["electricity", "water", "gas", "internet", "other"].map((k) => ({ value: k, label: labelFor(k) })) },
      { name: "provider_name", label: "Provider", type: "text", required: true },
      { name: "account_reference", label: "Account reference", type: "text", required: true },
      { name: "notes", label: "Notes", type: "textarea", help: "Account references only. Don't store passwords or API keys here." },
    ], (v) => post("utilities/", { kind: text(v, "kind"), account_reference: text(v, "account_reference"), provider_name: text(v, "provider_name"), notes: text(v, "notes") }), "Utility account recorded.");
  }
  function reading(id: string, provider: string) {
    moduleDialog(act, `Add a reading for ${provider}`, "Add reading", [
      { name: "read_on", label: "Date", type: "date", required: true, defaultValue: new Date().toISOString().slice(0, 10) },
      { name: "value", label: "Reading", type: "text", required: true },
      { name: "unit", label: "Unit", type: "select", required: true, options: METER_UNITS },
    ], (v) => post(`utilities/${id}/reading/`, { read_on: text(v, "read_on"), value: text(v, "value"), unit: text(v, "unit") }), "Reading recorded.");
  }
  return (
    <section aria-label="Utilities">
      <h3>Utilities</h3>
      <ModuleHead note="Account references only. Don't store passwords or API keys here." action={editor ? <Button type="button" variant="secondary" size="small" onClick={add}>Add a utility</Button> : null} />
      {(p.utilities || []).length ? (
        <ul className="plain-list">
          {(p.utilities || []).map((u) => {
            const last = u.readings[u.readings.length - 1];
            return (
              <li key={u.id}>
                <span>
                  <strong>{labelFor(u.kind)}</strong> <span className="muted small">{u.provider_name} · {u.account_reference}</span>
                  <span className="muted small block">
                    {last ? `Last reading ${last.value} ${last.unit} on ${formatDate(last.read_on)}` : "No readings yet"}
                    {u.readings.length > 1 ? ` · ${u.readings.length} readings` : ""}{u.notes ? ` · ${u.notes}` : ""}
                  </span>
                </span>
                {editor ? <Button type="button" size="small" variant="quiet" onClick={() => reading(u.id, u.provider_name)}>Add reading</Button> : null}
              </li>
            );
          })}
        </ul>
      ) : <p className="empty-line">No utility accounts.</p>}
    </section>
  );
}

export function Farm({ p, act, post, can }: { p: Detail; act: Act; post: Post; can: (a: string) => boolean }) {
  const show = FARM_TYPES.includes(p.property_type) || (p.farms || []).length > 0 || (p.livestock || []).length > 0;
  if (!show) return null;
  const editor = can("edit");
  function addUnit() {
    moduleDialog(act, "Add a farm unit", "Add farm unit", [
      { name: "name", label: "Farm unit", type: "text", required: true },
      { name: "use", label: "Use", type: "text", required: true },
    ], (v) => post("farms/", { name: text(v, "name"), use: text(v, "use") }), "Farm unit recorded.");
  }
  function addHerd() {
    moduleDialog(act, "Record livestock", "Record livestock", [
      { name: "species", label: "Species", type: "text", required: true },
      { name: "count", label: "Count", type: "number", required: true, min: 0, step: 1 },
      { name: "as_of", label: "As of", type: "date", required: true, defaultValue: new Date().toISOString().slice(0, 10) },
      { name: "farm_unit_id", label: "Farm unit", type: "select", placeholder: "Whole property", options: (p.farms || []).map((f) => ({ value: f.id, label: f.name })) },
    ], (v) => post("livestock/", { species: text(v, "species"), count: text(v, "count"), as_of: text(v, "as_of"), farm_unit_id: text(v, "farm_unit_id") || null }), "Livestock recorded.");
  }
  function movement(id: string, species: string) {
    moduleDialog(act, `Record a movement of ${species}`, "Record movement", [
      { name: "kind", label: "Movement", type: "select", required: true, defaultValue: "born", options: ["born", "died", "sold", "bought", "transferred"].map((k) => ({ value: k, label: labelFor(k) })) },
      { name: "quantity", label: "Quantity", type: "number", required: true, min: 1, step: 1 },
      { name: "reason", label: "Reason", type: "text", required: true },
    ], (v) => post(`livestock/${id}/move/`, { kind: text(v, "kind"), quantity: text(v, "quantity"), reason: text(v, "reason") }), "Movement recorded.");
  }
  return (
    <section aria-label="Farm and livestock">
      <h3>Farm and livestock</h3>
      <ModuleHead
        note="A head count changes only when you record a movement. This is a register, not a veterinary record."
        action={editor ? (
          <span className="cluster">
            <Button type="button" variant="quiet" size="small" onClick={addUnit}>Add a farm unit</Button>
            <Button type="button" variant="secondary" size="small" onClick={addHerd}>Record livestock</Button>
          </span>
        ) : null}
      />
      {(p.farms || []).length ? (
        <p className="muted small">Farm units: {(p.farms || []).map((f) => `${f.name} (${f.use})`).join(", ")}</p>
      ) : null}
      {(p.livestock || []).length ? (
        <ul className="ledger">
          {(p.livestock || []).map((g) => (
            <li key={g.id}>
              <span className="ledger-main">
                <span className="ledger-title">{g.species}</span>
                <span className="ledger-meta">
                  As of {formatDate(g.as_of)}{g.farm_unit ? ` · ${g.farm_unit}` : ""}
                  {g.movements.length ? ` · Last: ${labelFor(g.movements[g.movements.length - 1].kind).toLowerCase()} ${g.movements[g.movements.length - 1].quantity}` : ""}
                </span>
              </span>
              <span className="ledger-amount num">{g.count}</span>
              {editor ? <Button type="button" size="small" variant="quiet" onClick={() => movement(g.id, g.species)}>Movement</Button> : <span />}
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No livestock recorded.</p>}
    </section>
  );
}

const ACCESS_ACTIONS = ["view", "edit", "tenants", "maintenance", "inspections", "finance", "documents"];

export function Access({ p, act, post }: { p: Detail; act: Act; post: Post }) {
  const personName = usePersonNames("username");
  function grant() {
    moduleDialog(act, "Give someone access", "Grant access", [
      { name: "usernames", label: "People", type: "people", valueKey: "username", required: true, taken: (p.grants || []).filter((g) => !g.revoked).map((g) => g.grantee) },
      { name: "purpose", label: "Purpose", type: "text", required: true },
      { name: "part", label: "Where", type: "select", defaultValue: "", options: [{ value: "", label: "The whole property" }, ...partNames(p.components || [])], hidden: !p.components?.length },
      ...ACCESS_ACTIONS.map((a): FieldSpec => ({ name: `a_${a}`, label: `May ${a === "view" ? "view the record" : `work on ${a}`}`, type: "checkbox", defaultValue: a === "view" })),
    ], (v) => {
      const actions = ACCESS_ACTIONS.filter((a) => v[`a_${a}`] === true);
      if (!actions.length) throw new Error("Choose at least one thing they may do.");
      const names = Array.isArray(v.usernames) ? v.usernames : [];
      return addEach("usernames", names, personName, (username) => post("actions/grant/", { username, purpose: text(v, "purpose"), actions, component_ids: text(v, "part") ? [text(v, "part")] : [] }));
    }, "Access granted.");
  }
  const live = (p.grants || []).filter((g) => !g.revoked);
  return (
    <section aria-label="Access">
      <h3>Who else has access</h3>
      <ModuleHead action={<Button type="button" variant="secondary" size="small" onClick={grant}>Give access</Button>} />
      {live.length ? (
        <ul className="plain-list">
          {live.map((g) => (
            <li key={g.id}>
              <span>
                <strong>{g.grantee}</strong> <span className="muted small">{g.actions.map(labelFor).join(", ")}{g.component_ids?.length ? ` · only ${g.component_ids.map((id) => p.components?.find((c) => c.id === id)?.name || "a closed part").join(", ")}` : ""}</span>
                <span className="muted small block">{g.purpose}{g.expires_on ? ` · Until ${formatDate(g.expires_on)}` : ""}</span>
              </span>
              <Button type="button" size="small" variant="destructive" onClick={() => moduleDialog(act, `Revoke ${g.grantee}'s access`, "Revoke", [{ name: "reason", label: "Why revoke it?", type: "textarea", required: true }],
                (v) => post("actions/revoke/", { grant_id: g.id, reason: text(v, "reason") }), "Access revoked.")}>Revoke</Button>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">Nobody else has access.</p>}
    </section>
  );
}

const FARM_TYPES = ["agricultural", "farm", "plantation", "land"];
