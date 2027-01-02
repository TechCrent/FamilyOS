"use client";

/**
 * D17 Stages 2 and 3: the household's day-to-day running. The server sends only
 * what this person may see (staff see their own work, supplies they handle, meals
 * they cook, what to prepare for visitors, and a meter reading only when it is
 * their task). Buttons follow their powers.
 */
import { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { askForm } from "@/components/ui/ask";
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { Notice } from "@/components/ui/Notice";
import { SectionNav } from "@/components/ui/SectionNav";
import { Status } from "@/components/ui/Status";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { HouseholdTasks } from "./tasks";
import { Stage3, type Stage3Data } from "./stage3";
import { formatDate, labelFor, statusTone } from "@/lib/format";

type Ops = Stage3Data & {
  powers: string[]; level: string;
  responsibilities: { id: string; name: string; area: string; frequency: string; next_due: string; assignee: string | null; active: boolean }[];
  occurrences: { id: string; name: string; due_on: string; status: string; reviewed_note: string }[];
  staff: { id: string; name: string; role: string; schedule: string; duties: string }[];
  inventory: { id: string; name: string; category: string; unit: string; quantity: string; counted_quantity: string | null; counted_at: string | null;
    reorder_level: string | null; low: boolean; holding: string; expired: boolean; mine: boolean }[];
  shopping: { id: string; name: string; quantity: string; unit: string; status: string; automatic: boolean; requested_by: string | null;
    approved_by: string | null; shopper: string | null; note: string }[];
  meals: { id: string; date: string; slot: string; dish: string; alternatives: string; cook: string | null }[];
  dietary_notes: { id: string; person: string; kind: string; text: string }[];
  requests: { id: string; description: string; location: string; urgency: string; status: string; reported_by: string | null;
    property_status: string | null; resolution: string; progress?: string | null; can_say_not_fixed?: boolean }[];
  visits: { id: string; guest_name: string; arrives_on: string; leaves_on: string | null; host?: string; staff_preparation: string;
    requirements?: string; status?: string }[];
};

/** Opens a form dialog; build turns its values into [action, body]. Errors stay in the dialog. */
export type Dialog = (
  title: string, submitLabel: string, fields: FieldSpec[],
  build: (v: FormValues) => [string, object], done?: string, opts?: { destructive?: boolean; intro?: string },
) => void;

const label = (s: string) => labelFor(s);
const today = () => new Date().toISOString().slice(0, 10);
const qty = (name: string, fieldLabel: string): FieldSpec => ({ name, label: fieldLabel, type: "number", required: true, min: 0, step: 0.01 });

type Choice = { value: string; label: string };

export function Operations({ householdId, me, residents = [], hasProperty = true }: { householdId: string; me: string; residents?: Choice[]; hasProperty?: boolean }) {
  const [ops, setOps] = useState<Ops | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  // The open section lives in the address, so it can be linked and survives a reload.
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const asked = params.get("ops") || "running";
  const section = asked === "records" ? "cleaning" : asked; // an older link
  const setSection = (id: string) => {
    const query = new URLSearchParams(params.toString());
    if (id === "running") query.delete("ops");
    else query.set("ops", id);
    router.replace(`${pathname}?${query.toString()}`, { scroll: false });
  };
  // Only people who live here can be given household work.
  const whoLivesHere = (name: string, labelText: string): FieldSpec => residents.length
    ? { name, label: labelText, type: "select", options: [{ value: "", label: "Nobody yet" }, ...residents] }
    : { name, label: labelText, type: "text", placeholder: "Username", help: "Someone who lives in this household." };
  const path = `/households/${householdId}/operations/`;
  const ctx = () => ({ token: getToken(), familyGroupId: getFamilyGroupId() });
  const load = useCallback(async () => {
    try {
      setOps(await apiFetch<Ops>(`/households/${householdId}/operations/`, { token: getToken(), familyGroupId: getFamilyGroupId() }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load");
    }
  }, [householdId]);
  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);
  function post(action: string, body: object) {
    return apiFetch<Ops>(`${path}${action}/`, { method: "POST", ...ctx(), body: JSON.stringify(body) });
  }
  async function act(action: string, body: object, done?: string) {
    setError(null);
    setInfo(null);
    try {
      setOps(await post(action, body));
      if (done) setInfo(done);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    }
  }
  const dialog: Dialog = (title, submitLabel, fields, build, done, opts) => {
    void askForm({
      title, submitLabel, fields, destructive: opts?.destructive, intro: opts?.intro,
      onSubmit: async (v) => {
        const [action, body] = build(v);
        const next = await post(action, body);
        setError(null);
        setOps(next);
        setInfo(done || null);
      },
    });
  };
  if (!ops) return error ? <Notice tone="error">{error}</Notice> : null;
  const can = (p: string) => ops.powers.includes("all") || ops.powers.includes(p);
  const limited = ops.level === "limited";
  const missed = ops.occurrences.filter((o) => o.status === "missed");

  return (
    <section aria-label="Household operations" className="household-ops">
      <SectionNav crumb={2} label="Household operations" sections={[
        { id: "running", label: "Routines" },
        { id: "tasks", label: "Tasks" },
        { id: "meals", label: "Meals" },
        { id: "shopping", label: "Shopping" },
        { id: "supplies", label: "Supplies" },
        { id: "maintenance", label: "Repairs" },
        { id: "visitors", label: "Visitors" },
        ...(ops.staff.length ? [{ id: "staff", label: "Staff" }] : []),
        { id: "cleaning", label: "Cleaning" },
        { id: "utilities", label: "Utilities" },
        ...(!limited ? [{ id: "appliances", label: "Appliances" }] : []),
        ...(!limited || ops.vehicles.length ? [{ id: "transport", label: "Transport" }] : []),
        ...(!limited ? [{ id: "budgets", label: "Budgets" }] : []),
      ]} value={section} onChange={setSection} />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {info ? <Notice onDismiss={() => setInfo(null)}>{info}</Notice> : null}

      {section === "tasks" ? <section aria-label="Tasks"><HouseholdTasks householdId={householdId} /></section> : null}
      <section aria-label="Routines" hidden={section !== "running"}>
        <div className="section-head">
          <h3>{limited ? "My responsibilities" : "Routines"}</h3>
          {can("organise_activities") ? <Button type="button" variant="secondary" size="small" onClick={() => dialog("Add a routine", "Add routine", [
            { name: "name", label: "Routine", type: "text", required: true, placeholder: "For example, clean the water tank" },
            { name: "frequency", label: "How often", type: "select", required: true, defaultValue: "weekly", options: ["daily", "weekly", "monthly", "seasonal", "once"].map((x) => ({ value: x, label: label(x) })) },
            { name: "next_due", label: "First due", type: "date", required: true, defaultValue: today() },
            whoLivesHere("assignee", "Assigned to"),
          ], (v) => ["responsibility", { name: text(v, "name"), frequency: text(v, "frequency"), next_due: text(v, "next_due"), assignee: text(v, "assignee"), area: "cleaning" }],
          "Routine added; each time it falls due it becomes a task.")}>Add a routine</Button> : null}
        </div>
        {ops.responsibilities.filter((r) => r.active).length ? (
          <ul className="plain-list">
            {ops.responsibilities.filter((r) => r.active).map((r) => (
              <li key={r.id}>
                <span><strong>{r.name}</strong> <span className="muted small">{label(r.frequency)}</span>
                  <span className="muted small block">Next {formatDate(r.next_due)}{r.assignee ? ` · ${r.assignee}` : ""}</span></span>
              </li>
            ))}
          </ul>
        ) : <p className="empty-line">None.</p>}
        {missed.length ? (
          <>
            <h4 className="sub-head">Missed</h4>
            <ul className="plain-list" aria-label="Missed routines">
              {missed.map((o) => (
                <li key={o.id}>
                  <span>{o.name} <span className="muted small">on {formatDate(o.due_on)}{o.reviewed_note ? ` · ${o.reviewed_note}` : ""}</span></span>
                  <span className="cluster">
                    <Status tone="danger">Missed</Status>
                    {!o.reviewed_note && can("organise_activities") ? (
                      <Button type="button" size="small" variant="quiet" onClick={() => dialog(`Review: ${o.name}`, "Save review", [{ name: "note", label: "What happened?", type: "textarea", required: true }],
                        (v) => ["missed-review", { id: o.id, note: text(v, "note") }])}>Review</Button>
                    ) : null}
                  </span>
                </li>
              ))}
            </ul>
          </>
        ) : null}
      </section>

      {ops.staff.length ? (
        <section aria-label="Staff" hidden={section !== "staff"}>
          <h3>{limited ? "My arrangement" : "Staff"}</h3>
          <ul className="plain-list">{ops.staff.map((s) => (
            <li key={s.id}><span><strong>{s.name}</strong> <span className="muted small">{label(s.role)}</span>
              {s.schedule || s.duties ? <span className="muted small block">{[s.schedule, s.duties].filter(Boolean).join(" · ")}</span> : null}</span></li>
          ))}</ul>
        </section>
      ) : null}

      <section aria-label="Supplies" hidden={section !== "supplies"}>
        <div className="section-head">
          <h3>Supplies</h3>
          {!limited ? <Button type="button" variant="secondary" size="small" onClick={() => dialog("Add a supply", "Add supply", [
            { name: "name", label: "Item", type: "text", required: true },
            { name: "quantity", label: "Quantity", type: "text" },
            { name: "unit", label: "Unit", type: "text", defaultValue: "each" },
            { name: "reorder_level", label: "Reorder at", type: "text", help: "Falling to this adds it to the shopping list." },
            { name: "holding", label: "Whose", type: "select", required: true, defaultValue: can("manage_supplies") ? "shared" : "personal",
              options: (can("manage_supplies") ? ["shared", "staff", "restricted", "personal"] : ["personal"]).map((x) => ({ value: x, label: x === "personal" ? "Mine (private)" : label(x) })) },
          ], (v) => ["item", { name: text(v, "name"), quantity: text(v, "quantity"), unit: text(v, "unit"), reorder_level: text(v, "reorder_level"), holding: text(v, "holding") }])}>Add a supply</Button> : null}
        </div>
        {ops.inventory.length ? (
          <ul className="plain-list">
            {ops.inventory.map((i) => {
              const actions: MenuAction[] = [
                { label: "Record use", onSelect: () => dialog(`Use ${i.name}`, "Record use", [qty("quantity", `How much ${i.unit} was used?`)], (v) => ["stock", { id: i.id, kind: "use", quantity: text(v, "quantity") }]) },
                { label: "Add stock", hidden: !(can("manage_supplies") || i.mine), onSelect: () => dialog(`Add ${i.name}`, "Add stock", [qty("quantity", `How much ${i.unit} was added?`)], (v) => ["stock", { id: i.id, kind: "add", quantity: text(v, "quantity") }]) },
                { label: "Record a count", hidden: !(can("manage_supplies") || i.mine), onSelect: () => dialog(`Count ${i.name}`, "Record count", [qty("quantity", `Physical count (${i.unit})`)], (v) => ["stock", { id: i.id, kind: "count", quantity: text(v, "quantity") }], "Count recorded.") },
              ];
              return (
                <li key={i.id} aria-label={`Supply ${i.name}`}>
                  <span><strong>{i.name}</strong> <span className="muted small">about {i.quantity} {i.unit}</span>
                    <span className="muted small block">{i.counted_quantity !== null ? `Counted ${i.counted_quantity} on ${formatDate(i.counted_at || "")}` : "Not counted yet"}{i.holding !== "shared" ? ` · ${i.mine ? "Mine" : label(i.holding)}` : ""}</span></span>
                  <span className="cluster">
                    {i.low ? <Status tone="danger">Low</Status> : null}
                    {i.expired ? <Status tone="warning">Expired</Status> : null}
                    <ActionMenu label={`Actions for ${i.name}`} actions={actions} />
                  </span>
                </li>
              );
            })}
          </ul>
        ) : <p className="empty-line">No supplies listed.</p>}
      </section>

      <section aria-label="Shopping" hidden={section !== "shopping"}>
        <div className="section-head">
          <h3>{limited ? "Shopping I'm asked to do" : "Shopping list"}</h3>
          {!limited ? <Button type="button" variant="secondary" size="small" onClick={() => dialog("Add to the shopping list", "Add to list", [
            { name: "name", label: "What's needed", type: "text", required: true },
            { name: "quantity", label: "Quantity", type: "text", defaultValue: "1" },
          ], (v) => ["shopping", { name: text(v, "name"), quantity: text(v, "quantity"), unit: "each" }], "Added; it waits for approval.", { intro: "A request isn't approved spending; someone else approves it." })}>Add to the list</Button> : null}
        </div>
        <p className="muted small">A request isn&apos;t approved spending; someone else approves it.</p>
        {ops.shopping.filter((s) => s.status !== "cancelled").length ? (
          <ul className="plain-list">
            {ops.shopping.filter((s) => s.status !== "cancelled").map((s) => {
              const actions: MenuAction[] = [
                { label: "Approve", hidden: !(s.status === "requested" && can("approve_requests") && s.requested_by !== me),
                  onSelect: () => dialog(`Approve ${s.name}`, "Approve", [whoLivesHere("shopper", "Who buys it?")],
                    (v) => ["shopping-decide", { id: s.id, approve: true, shopper: text(v, "shopper") }], "Approved.") },
                { label: "Mark bought", hidden: !(s.status === "approved" && (s.shopper === me || can("manage_supplies"))),
                  onSelect: () => dialog(`Mark ${s.name} bought`, "Mark bought", [{ name: "actual_cost", label: "What did it cost?", type: "money", min: 0, step: 0.01, help: "Optional." }],
                    (v) => ["shopping-bought", { id: s.id, actual_cost: text(v, "actual_cost") }], "Bought; stock updated.") },
                { label: "Decline", destructive: true, hidden: !(s.status === "requested" && can("approve_requests") && s.requested_by !== me),
                  onSelect: () => dialog(`Decline ${s.name}`, "Decline", [{ name: "note", label: "Why decline?", type: "textarea", required: true }],
                    (v) => ["shopping-decide", { id: s.id, approve: false, note: text(v, "note") }], undefined, { destructive: true }) },
              ];
              return (
                <li key={s.id} aria-label={`Shopping ${s.name}`}>
                  <span>{s.name} <span className="muted small">{s.quantity} {s.unit}</span>
                    <span className="muted small block">{[s.requested_by ? `Asked by ${s.requested_by}` : null, s.approved_by ? `${s.status === "declined" ? "Declined" : "Approved"} by ${s.approved_by}` : null, s.shopper ? `Shopper ${s.shopper}` : null].filter(Boolean).join(" · ")}</span></span>
                  <span className="cluster">
                    {s.automatic ? <Status tone="warning">Low stock</Status> : null}
                    <Status tone={statusTone(s.status)}>{label(s.status)}</Status>
                    {actions.some((a) => !a.hidden) ? <ActionMenu label={`Actions for ${s.name}`} actions={actions} /> : null}
                  </span>
                </li>
              );
            })}
          </ul>
        ) : <p className="empty-line">Nothing to buy.</p>}
      </section>

      <section aria-label="Meals" hidden={section !== "meals"}>
        <div className="section-head">
          <h3>{limited ? "Meals I'm cooking" : "Meals"}</h3>
          <span className="cluster">
            {!limited && residents.some((r) => r.value === me) ? <Button type="button" variant="quiet" size="small" onClick={() => dialog("Add your dietary need", "Save", [
              { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "preference", options: ["preference", "religious", "allergy", "medical", "temporary"].map((k) => ({ value: k, label: label(k) })) },
              { name: "text", label: "Describe it", type: "textarea", required: true },
              { name: "share_with_cooks", label: "Share with whoever cooks", type: "checkbox" },
            ], (v) => ["dietary", { kind: text(v, "kind"), text: text(v, "text"), share_with_cooks: v.share_with_cooks === true }], "Recorded.")}>Add my dietary need</Button> : null}
            {can("organise_activities") ? <Button type="button" variant="secondary" size="small" onClick={() => dialog("Plan a meal today", "Plan meal", [
              { name: "dish", label: "Dish", type: "text", required: true },
              { name: "slot", label: "Meal", type: "select", required: true, defaultValue: "dinner", options: ["breakfast", "lunch", "dinner", "snack"].map((k) => ({ value: k, label: label(k) })) },
              whoLivesHere("cook", "Cook"),
            ], (v) => ["meal", { date: today(), slot: text(v, "slot") || "dinner", dish: text(v, "dish"), cook: text(v, "cook") }])}>Plan a meal today</Button> : null}
          </span>
        </div>
        {ops.meals.length ? (
          <ul className="plain-list">
            {ops.meals.map((m) => (
              <li key={m.id}><span><strong>{m.dish}</strong> <span className="muted small">{formatDate(m.date)} · {label(m.slot)}</span>
                {m.alternatives || m.cook ? <span className="muted small block">{[m.alternatives ? `Also: ${m.alternatives}` : null, m.cook ? `Cook ${m.cook}` : null].filter(Boolean).join(" · ")}</span> : null}</span></li>
            ))}
          </ul>
        ) : <p className="empty-line">No meals planned.</p>}
        {ops.dietary_notes.length ? (
          <>
            <h4 className="sub-head">Dietary notes</h4>
            <ul className="plain-list" aria-label="Dietary notes">{ops.dietary_notes.map((n) => (
              <li key={n.id}><span><strong>{n.person}</strong> <span className="muted small">{label(n.kind)}</span><span className="block">{n.text}</span></span></li>
            ))}</ul>
          </>
        ) : null}
      </section>

      <section aria-label="Repairs" hidden={section !== "maintenance"}>
        <div className="section-head">
          <h3>Repairs</h3>
          <Button type="button" variant="secondary" size="small" onClick={() => dialog("Report a repair", "Report", [
            { name: "description", label: "What's broken?", type: "textarea", required: true },
            { name: "location", label: "Where?", type: "text" },
          ], (v) => ["request", { description: text(v, "description"), location: text(v, "location") }], "Reported.")}>Report a repair</Button>
        </div>
        {ops.requests.length ? (
          <ul className="plain-list">
            {ops.requests.map((r) => (
              <li key={r.id} aria-label={`Repair ${r.description}`}>
                <span>{r.description}{r.location ? <span className="muted small"> · {r.location}</span> : null}
                  {r.property_status || r.resolution ? <span className="muted small block">{[r.progress === "not_fixed" ? "Reported as not fixed" : r.property_status ? `Property management: ${label(r.property_status)}` : null, r.resolution || null].filter(Boolean).join(" · ")}</span> : null}</span>
                <span className="cluster">
                  <Status tone={statusTone(r.status)}>{label(r.status)}</Status>
                  {r.can_say_not_fixed ? (
                    <Button type="button" size="small" variant="secondary" onClick={() => dialog("It's not fixed", "Tell them", [{ name: "note", label: "What is still wrong?", type: "textarea" }],
                      (v) => ["request-not-fixed", { id: r.id, note: text(v, "note") }], "They have been told.")}>It's not fixed</Button>
                  ) : null}
                  {can("report_maintenance") && ["reported", "acknowledged", "in_progress"].includes(r.status) ? (
                    <ActionMenu label={`Actions for ${r.description}`} actions={[
                      { label: "Mark resolved", onSelect: () => dialog("Mark the repair resolved", "Mark resolved", [{ name: "note", label: "How was it fixed?", type: "textarea", required: true }],
                        (v) => ["request-status", { id: r.id, status: "resolved", note: text(v, "note") }]) },
                      { label: "Pass to property management", hidden: !hasProperty, onSelect: () => dialog("Pass to property management", "Pass it on", [
                        { name: "category", label: "Building category", type: "text", defaultValue: "general", suggestions: ["general", "plumbing", "electrical", "roofing", "structural"].map((x) => ({ value: x, label: label(x) })) },
                      ], (v) => ["request-escalate", { id: r.id, category: text(v, "category") || "general" }], "Passed to property management, which now holds the record.",
                      { intro: "Property management then holds the record." }) },
                    ]} />
                  ) : null}
                </span>
              </li>
            ))}
          </ul>
        ) : <p className="empty-line">No repairs reported.</p>}
      </section>

      <section aria-label="Visitors" hidden={section !== "visitors"}>
        <div className="section-head">
          <h3>{limited ? "Visitors to prepare for" : "Visitors"}</h3>
          {!limited ? <Button type="button" variant="secondary" size="small" onClick={() => dialog("Plan a visit", "Plan visit", [
            { name: "guest_name", label: "Who is visiting?", type: "text", required: true },
            { name: "arrives_on", label: "Arriving", type: "date", required: true, defaultValue: today() },
            { name: "staff_preparation", label: "What should staff prepare?", type: "textarea" },
          ], (v) => ["visit", { guest_name: text(v, "guest_name"), arrives_on: text(v, "arrives_on") || today(), staff_preparation: text(v, "staff_preparation") }], "Visit planned.")}>Plan a visit</Button> : null}
        </div>
        {ops.visits.length ? (
          <ul className="plain-list">
            {ops.visits.map((v) => (
              <li key={v.id}>
                <span><strong>{v.guest_name}</strong> <span className="muted small">{formatDate(v.arrives_on)}{v.leaves_on ? ` to ${formatDate(v.leaves_on)}` : ""}{v.host ? ` · host ${v.host}` : ""}</span>
                  {v.staff_preparation ? <span className="muted small block">Prepare: {v.staff_preparation}</span> : null}</span>
                <span className="cluster">
                  {v.status ? <Status tone={statusTone(v.status)}>{label(v.status)}</Status> : null}
                  {v.host === me && v.status === "expected" ? <Button type="button" size="small" variant="quiet" onClick={() => void act("visit-status", { id: v.id, status: "arrived" })}>Arrived</Button> : null}
                  {v.host === me && v.status === "arrived" ? <Button type="button" size="small" variant="quiet" onClick={() => void act("visit-status", { id: v.id, status: "departed" })}>Departed</Button> : null}
                </span>
              </li>
            ))}
          </ul>
        ) : <p className="empty-line">No visitors expected.</p>}
      </section>

      <div>
        <Stage3 section={section} ops={ops} act={act} dialog={dialog} can={can} limited={limited} me={me} residents={residents} />
      </div>
    </section>
  );
}
