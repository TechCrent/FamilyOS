"use client";

/**
 * D17 Stage 3, on the same operations API. Staff and guests never receive
 * utility account references. Trip private notes arrive only for the keeper
 * and household administrators. A budget is a plan; the figures stay in Finance.
 */
import { apiFetch } from "@/lib/api";
import { Button } from "@/components/ui/Button";
import { text, type FieldSpec } from "@/components/ui/FormDialog";
import { Status } from "@/components/ui/Status";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { formatDate, formatMoney, labelFor, statusTone } from "@/lib/format";
import { CURRENCIES, METER_UNITS, HOME_CURRENCY } from "@/lib/choices";
import type { Dialog } from "./operations";

export type Stage3Data = {
  checklists: { id: string; name: string; tasks: string[] }[];
  cleaning_occurrences: { id: string; name: string; tasks: string[]; due_on: string; status: string; assignee: string | null }[];
  appliances: { id: string; name: string; location: string; warranty_until: string | null; notes: string; warranty_is_claim: boolean }[];
  utilities: { id: string; kind: string; provider: string; reference: string; next_reading_on: string | null; assignee: string | null;
    readings: { read_on: string; value: string; unit: string }[] }[];
  readings_due: { id: string; kind: string; due_on: string | null }[];
  vehicles: { id: string; name: string; kind: string; keeper: string }[];
  trips: { id: string; vehicle: string; when: string; purpose: string; driver: string | null; private_note: string | null }[];
  budgets: { id: string; name: string; finance_entity_id: string | null; period_start: string; period_end: string;
    planned_amount: string; currency: string; figures: string }[];
};

const today = () => new Date().toISOString().slice(0, 10);
const label = (s: string) => labelFor(s);
const READING: FieldSpec[] = [
  { name: "value", label: "Reading", type: "text", required: true },
  { name: "unit", label: "Unit", type: "select", required: true, options: METER_UNITS },
];

/** Finance workspaces to link a budget to; a typed ID when the list can't be read. */
async function financeField(): Promise<FieldSpec> {
  try {
    const rows = await apiFetch<{ id: string; name: string }[]>("/finance/entities/", { token: getToken(), familyGroupId: getFamilyGroupId() });
    if (!Array.isArray(rows)) throw new Error("not a list");
    return { name: "finance_entity_id", label: "Finance workspace", type: "select", placeholder: "None", options: rows.map((e) => ({ value: e.id, label: e.name })) };
  } catch {
    return { name: "finance_entity_id", label: "Finance entity ID", type: "text", help: "Optional. The finance list could not be loaded." };
  }
}

export function Stage3({
  section, ops, act, dialog, can, limited, me, residents = [],
}: {
  section: string;
  ops: Stage3Data;
  act: (action: string, body: object, done?: string) => void;
  dialog: Dialog;
  can: (power: string) => boolean;
  limited: boolean;
  me: string;
  residents?: { value: string; label: string }[];
}) {
  // Only people who live here can hold household work.
  const resident = (name: string, labelText: string, required = false): FieldSpec => residents.length
    ? { name, label: labelText, type: "select", required, placeholder: "Choose someone", options: residents }
    : { name, label: labelText, type: "text", required, placeholder: "Username", help: "Someone who lives in this household." };
  async function addBudget() {
    const finance = await financeField();
    dialog("Add a budget plan", "Save plan", [
      { name: "name", label: "Budget name", type: "text", required: true },
      { name: "period_start", label: "From", type: "date", required: true, defaultValue: today() },
      { name: "period_end", label: "To", type: "date", required: true, defaultValue: today() },
      { name: "planned_amount", label: "Planned amount", type: "money", required: true, min: 0, step: 0.01 },
      { name: "currency", label: "Currency", type: "select", required: true, defaultValue: HOME_CURRENCY, options: CURRENCIES },
      finance,
    ], (v) => ["budget", {
      name: text(v, "name"), period_start: text(v, "period_start"), period_end: text(v, "period_end"), planned_amount: text(v, "planned_amount"),
      currency: text(v, "currency"), finance_entity_id: text(v, "finance_entity_id") || null,
    }], "Budget plan saved. Figures stay in Finance.", { intro: "A plan only. Money movements stay in Finance." });
  }

  return (
    <>
      <section aria-label="Cleaning checklists" hidden={section !== "cleaning"}>
        <div className="section-head">
          <h3>Cleaning checklists</h3>
          {can("organise_activities") ? <Button type="button" variant="secondary" size="small" onClick={() => dialog("Add a checklist", "Add checklist", [
            { name: "name", label: "Checklist name", type: "text", required: true },
            { name: "tasks", label: "Tasks", type: "textarea", required: true, help: "Separate tasks with commas." },
          ], (v) => ["checklist", { name: text(v, "name"), tasks: text(v, "tasks").split(",").map((t) => t.trim()).filter(Boolean) }], "Checklist added.")}>Add a checklist</Button> : null}
        </div>
        {ops.checklists.length ? (
          <ul className="plain-list">
            {ops.checklists.map((c) => (
              <li key={c.id}>
                <span><strong>{c.name}</strong><span className="muted small block">{c.tasks.join(", ")}</span></span>
                {can("organise_activities") ? (
                  <Button type="button" size="small" variant="quiet" onClick={() => dialog(`Schedule ${c.name}`, "Schedule", [
                    { name: "due_on", label: "Date", type: "date", required: true, defaultValue: today() },
                    resident("assignee", "Assign to", true),
                  ], (v) => ["checklist-occurrence", { id: c.id, due_on: text(v, "due_on") || today(), assignee: text(v, "assignee") }], "Checklist scheduled. A missed one stays on the list.")}>Schedule</Button>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
        {ops.cleaning_occurrences.length ? (
          <ul className="plain-list" aria-label="Checklist occurrences">
            {ops.cleaning_occurrences.map((o) => (
              <li key={o.id}>
                <span>{o.name} <span className="muted small">on {formatDate(o.due_on)}{o.assignee ? ` · ${o.assignee}` : ""}{o.status === "missed" ? " · kept for review" : ""}</span></span>
                <span className="cluster">
                  <Status tone={o.status === "missed" ? "danger" : statusTone(o.status)}>{label(o.status)}</Status>
                  {o.status === "pending" && (o.assignee === me || can("organise_activities")) ? (
                    <Button type="button" size="small" variant="quiet" onClick={() => void act("checklist-done", { id: o.id }, "Marked done.")}>Done</Button>
                  ) : null}
                </span>
              </li>
            ))}
          </ul>
        ) : null}
        {ops.checklists.length === 0 && ops.cleaning_occurrences.length === 0 ? <p className="empty-line">None.</p> : null}
      </section>

      {!limited ? (
        <section aria-label="Appliances" hidden={section !== "appliances"}>
          <div className="section-head">
            <h3>Appliances</h3>
            {can("manage_information") ? <Button type="button" variant="secondary" size="small" onClick={() => dialog("Add an appliance", "Add appliance", [
              { name: "name", label: "Appliance", type: "text", required: true },
              { name: "location", label: "Where it is", type: "text" },
              { name: "warranty_until", label: "Warranty until", type: "date" },
            ], (v) => ["appliance", { name: text(v, "name"), location: text(v, "location"), warranty_until: text(v, "warranty_until") || null }], "Appliance recorded.")}>Add an appliance</Button> : null}
          </div>
          <p className="muted small">A warranty date is a reminder for the coordinator, not proof of a claim.</p>
          {ops.appliances.length ? (
            <ul className="plain-list">
              {ops.appliances.map((a) => (
                <li key={a.id}>
                  <span><strong>{a.name}</strong> <span className="muted small">{a.location}</span>
                    {a.warranty_until || a.notes ? <span className="muted small block">{[a.warranty_until ? `Warranty until ${formatDate(a.warranty_until)}` : null, a.notes || null].filter(Boolean).join(" · ")}</span> : null}</span>
                </li>
              ))}
            </ul>
          ) : <p className="empty-line">None recorded.</p>}
        </section>
      ) : null}

      <section aria-label="Utilities" hidden={section !== "utilities"}>
        <div className="section-head">
          <h3>{limited ? "Readings due" : "Utilities"}</h3>
          {!limited && can("manage_information") ? <Button type="button" variant="secondary" size="small" onClick={() => dialog("Add a utility account", "Add utility", [
            { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "electricity", options: ["electricity", "water", "gas", "internet", "telephone", "waste", "other"].map((k) => ({ value: k, label: label(k) })) },
            { name: "provider", label: "Provider", type: "text", required: true },
            { name: "reference", label: "Account reference", type: "text", required: true },
            { name: "next_reading_on", label: "Next reading", type: "date" },
            resident("assignee", "Reading assigned to"),
          ], (v) => ["utility", { kind: text(v, "kind"), provider: text(v, "provider"), reference: text(v, "reference"), next_reading_on: text(v, "next_reading_on"), assignee: text(v, "assignee") }],
          "Utility account recorded. The reference stays with the household.")}>Add a utility</Button> : null}
        </div>
        {limited ? (
          ops.readings_due.length ? (
            <ul className="plain-list">
              {ops.readings_due.map((r) => (
                <li key={r.id}>
                  <span>{label(r.kind)} reading{r.due_on ? <span className="muted small"> · due {formatDate(r.due_on)}</span> : null}</span>
                  <Button type="button" size="small" variant="quiet" onClick={() => dialog(`Record the ${label(r.kind).toLowerCase()} reading`, "Record", READING,
                    (v) => ["reading", { id: r.id, date: today(), value: text(v, "value"), unit: text(v, "unit") }], "Reading recorded.")}>Record</Button>
                </li>
              ))}
            </ul>
          ) : <p className="empty-line">Nothing due for you.</p>
        ) : ops.utilities.length ? (
          <ul className="plain-list">
            {ops.utilities.map((u) => {
              const last = u.readings[u.readings.length - 1];
              return (
                <li key={u.id} aria-label={`Utility ${u.kind}`}>
                  <span><strong>{label(u.kind)}</strong> <span className="muted small">{u.provider} · {u.reference}</span>
                    <span className="muted small block">{[u.next_reading_on ? `Next reading ${formatDate(u.next_reading_on)}` : null, last ? `Last ${last.value} ${last.unit}` : "No readings yet"].filter(Boolean).join(" · ")}</span></span>
                  <Button type="button" size="small" variant="quiet" onClick={() => dialog(`Record a ${label(u.kind).toLowerCase()} reading`, "Record reading", READING,
                    (v) => ["reading", { id: u.id, date: today(), value: text(v, "value"), unit: text(v, "unit") }], "Reading recorded.")}>Record reading</Button>
                </li>
              );
            })}
          </ul>
        ) : <p className="empty-line">No utility accounts.</p>}
      </section>

      {!limited || ops.vehicles.length ? (
        <section aria-label="Transport" hidden={section !== "transport"}>
          <div className="section-head">
            <h3>Transport</h3>
            {can("organise_activities") ? <Button type="button" variant="secondary" size="small" onClick={() => dialog("Add a vehicle", "Add vehicle", [
              { name: "name", label: "Name", type: "text", required: true },
              { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "car", options: ["car", "driver", "other"].map((k) => ({ value: k, label: label(k) })) },
              resident("keeper", "Keeper", true),
            ], (v) => ["vehicle", { name: text(v, "name"), kind: text(v, "kind"), keeper: text(v, "keeper") }], "Vehicle added.")}>Add a vehicle</Button> : null}
          </div>
          <p className="muted small">A log of trips the household typed. This is not live tracking.</p>
          {ops.vehicles.length ? (
            <ul className="plain-list">
              {ops.vehicles.map((v) => (
                <li key={v.id}>
                  <span><strong>{v.name}</strong> <span className="muted small">{label(v.kind)} · keeper {v.keeper}</span></span>
                  {can("organise_activities") ? (
                    <Button type="button" size="small" variant="quiet" onClick={() => dialog(`Log a trip in ${v.name}`, "Log trip", [
                      { name: "purpose", label: "What was the trip for?", type: "text", required: true },
                      resident("driver", "Driver", true),
                      { name: "private_note", label: "Private note", type: "textarea", help: "Optional. Only the keeper and administrators see it." },
                    ], (x) => ["trip", { id: v.id, when: today(), purpose: text(x, "purpose"), driver: text(x, "driver"), private_note: text(x, "private_note") }], "Trip logged.")}>Log a trip</Button>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : <p className="empty-line">No vehicles.</p>}
          {ops.trips.length ? (
            <>
              <h4 className="sub-head">Trips</h4>
              <ul className="plain-list" aria-label="Trips">
                {ops.trips.map((t) => (
                  <li key={t.id}>
                    <span>{t.purpose} <span className="muted small">{formatDate(t.when.slice(0, 10))} · {t.vehicle}{t.driver ? ` · ${t.driver}` : ""}</span>
                      {t.private_note ? <span className="muted small block">{t.private_note}</span> : null}</span>
                  </li>
                ))}
              </ul>
            </>
          ) : null}
        </section>
      ) : null}

      {!limited ? (
        <section aria-label="Household budgets" hidden={section !== "budgets"}>
          <div className="section-head">
            <h3>Household budgets</h3>
            {can("approve_requests") ? <Button type="button" variant="secondary" size="small" onClick={() => void addBudget()}>Add a budget plan</Button> : null}
          </div>
          <p className="muted small">A plan for the household. Money movements stay in Finance, and this does not add up anyone&apos;s private spending.</p>
          {ops.budgets.length ? (
            <ul className="ledger">
              {ops.budgets.map((b) => (
                <li key={b.id}>
                  <span className="ledger-main">
                    <span className="ledger-title">{b.name}</span>
                    <span className="ledger-meta">{formatDate(b.period_start)} to {formatDate(b.period_end)}{b.finance_entity_id ? " · Linked to Finance" : ""} · {b.figures}</span>
                  </span>
                  <span className="ledger-amount num">{formatMoney(b.planned_amount, b.currency)}</span>
                  <span />
                </li>
              ))}
            </ul>
          ) : <p className="empty-line">No budget plans.</p>}
        </section>
      ) : null}
    </>
  );
}
