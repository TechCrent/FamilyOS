"use client";

/** Who runs a property, or what a business runs: offers, terms and rent. The console offers and ends for family places; it never accepts for a business. */
import { Eye, EyeOff } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { askForm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { ErrorText } from "@/components/ui/ErrorText";
import { text, type FieldSpec } from "@/components/ui/FormDialog";
import { chargeField, chargeToSend } from "../finance/charges";
import { Pager, useLocalPages } from "@/components/ui/Pager";
import { Status } from "@/components/ui/Status";
import { amountProblem, amountText, hideAmount, toneClass, toned } from "@/lib/deals";
import { formatDate, labelFor } from "@/lib/format";
import { KIND_LINES, offerPayload, offerProblem, openCharges, operatorMeta, rentState, rentTone, sortOperators, type OfferForm, type Operator, type OperatorKind, type OperatorList, type RentAccounts, type RentPaid } from "@/lib/operators";
import { partNames, type Part } from "@/lib/propertyParts";
import { showPlaceInfo } from "@/components/place/PlaceKit";
import { apiContext, useResource } from "@/lib/useApi";
import type { Act } from "./types";
import { useAmountsShown } from "@/lib/amountsShown";

const TONES = { offered: "warning", active: "success", ended: "neutral", declined: "neutral", withdrawn: "neutral" } as const;
const today = () => new Date().toISOString().slice(0, 10);
type Where = { propertyId: string; parts: Part[] } | { businessId: string };

export function Operators({ where, act }: { where: Where; act: Act }) {
  const forBusiness = "businessId" in where;
  const { data, error, reload } = useResource<OperatorList>(forBusiness ? `/properties/operated/?business_id=${where.businessId}` : `/properties/${where.propertyId}/operators/`);
  const [shown, setShown] = useAmountsShown();
  const { setPage, ...view } = useLocalPages(sortOperators(data?.agreements || []));
  if (!data) return error ? <ErrorText>Could not load this.</ErrorText> : <p className="muted">Loading…</p>;
  const money = (words: string, tone: "in" | "out" | "move" = "move") => <strong className={`num ${shown ? toneClass(tone) : ""}`}>{shown ? words : hideAmount(words)}</strong>;

  async function send(propertyId: string, path: string, body: object, done: string) {
    await apiFetch(`/properties/${propertyId}/operators/${path}`, { method: "POST", ...apiContext(), body: JSON.stringify(body) });
    await reload();
    act(async () => undefined, done);
  }
  function offer() {
    if (forBusiness) return;
    if (!data!.businesses?.length) {
      act(async () => { throw new Error("There is no approved business yet. Register one first."); });
      return;
    }
    void askForm({
      title: "Offer it to a business", submitLabel: "Offer it", intro: (data!.kinds || []).map((k) => `${k.label}: ${KIND_LINES[k.value]}`).join(" "),
      fields: [
        { name: "business", label: "Business", type: "select", required: true, placeholder: "Choose a business", options: data!.businesses.map((b) => ({ value: b.id, label: b.name })) },
        ...(where.parts.length ? [{ name: "part", label: "What it runs", type: "select", defaultValue: "", options: [{ value: "", label: "The whole property" }, ...partNames(where.parts)] } satisfies FieldSpec] : []),
        { name: "kind", label: "How?", type: "select", required: true, defaultValue: "management", options: (data!.kinds || []).map((k) => ({ value: k.value, label: k.label })) },
        { name: "rent", label: "Rent (optional)", type: "money", when: (v) => v.kind === "lease" },
        { name: "frequency", label: "How often?", type: "select", defaultValue: "monthly", options: data!.frequencies || [], when: (v) => v.kind === "lease" && Boolean(v.rent) },
        { name: "starts", label: "Starts", type: "date", required: true, defaultValue: today() },
        { name: "ends", label: "Ends (optional)", type: "date" },
        { name: "limit", label: "Repairs it can approve alone, up to", type: "money", help: "Leave empty if the owner approves every repair." },
        { name: "notes", label: "Notes (optional)", type: "textarea" },
      ],
      onSubmit: async (v) => {
        const f: OfferForm = { business: text(v, "business"), part: text(v, "part"), kind: text(v, "kind") as OperatorKind, starts: text(v, "starts"), ends: text(v, "ends"), limit: text(v, "limit"), rent: text(v, "rent"), frequency: text(v, "frequency") || "monthly", notes: text(v, "notes") };
        const problem = offerProblem(f);
        if (problem) throw new Error(problem);
        await send(where.propertyId, "", offerPayload(f), "Offered.");
      },
    });
  }
  const why = (a: Operator, title: string, path: string, submitLabel: string, done: string, intro?: string) => void askForm({
    title, intro, submitLabel, destructive: true, fields: [{ name: "reason", label: "Why?", type: "textarea", required: true }],
    onSubmit: (v) => send(a.property.id, `${a.id}/${path}`, { reason: text(v, "reason") }, done),
  });
  const sure = (a: Operator, title: string, path: string, submitLabel: string, done: string) => void askForm({ title, submitLabel, fields: [], onSubmit: () => send(a.property.id, `${a.id}/${path}`, {}, done) });
  const change = (a: Operator) => void askForm({
    title: "Change the terms", submitLabel: "Save",
    fields: [
      { name: "limit", label: "Repairs it can approve alone", type: "money", currency: a.currency, required: true, defaultValue: a.repair_limit },
      { name: "ends", label: "Ends (optional)", type: "date", defaultValue: a.ends_on || "" },
      { name: "notes", label: "Notes (optional)", type: "textarea", defaultValue: a.notes },
    ],
    onSubmit: (v) => send(a.property.id, `${a.id}/change/`, { repair_limit: text(v, "limit"), ends_on: text(v, "ends") || null, notes: text(v, "notes") }, "Saved."),
  });
  async function pay(a: Operator) {
    const from = await apiFetch<RentAccounts>(`/properties/${a.property.id}/operators/${a.id}/rent/`, apiContext()).catch(() => null);
    if (!from) {
      act(async () => { throw new Error("Could not open the rent. Try again."); });
      return;
    }
    const charges = openCharges({ charges: from.charges || [] });
    void askForm({
      title: "Pay rent", submitLabel: "Record the payment",
      fields: [
        ...(charges.length ? [{ name: "charge", label: "Which rent?", type: "select", defaultValue: "", options: [{ value: "", label: "No particular one" }, ...charges.map((c) => ({ value: c.id, label: `Due ${formatDate(c.due_on)}` }))] } satisfies FieldSpec] : []),
        { name: "amount", label: "Amount", type: "money", currency: a.currency, required: true, defaultValue: a.rent_amount || "" },
        { name: "paid_on", label: "Paid on", type: "date", required: true, defaultValue: today(), max: today() },
        { name: "account", label: "From which account?", type: "select", required: true, options: from.accounts.map((x) => ({ value: x.id, label: x.name })) },
        // Its name is its own: "charge" above is the rent that is being paid.
        chargeField({ name: "money_charge", account: (v) => text(v, "account"), amount: (v) => text(v, "amount"), currency: a.currency }),
      ],
      onSubmit: async (v) => {
        const problem = amountProblem(text(v, "amount"));
        if (problem) throw new Error(problem);
        await send(a.property.id, `${a.id}/rent/`, { amount: text(v, "amount"), paid_on: text(v, "paid_on"), account_id: text(v, "account"), ...chargeToSend(v, text(v, "account"), "money_charge"), ...(text(v, "charge") ? { charge_id: text(v, "charge") } : {}) }, "Recorded. The owner's side confirms it.");
      },
    });
  }
  const payment = (a: Operator, p: RentPaid) => {
    const side = a.side === "both" ? (forBusiness ? "operator" : "owner") : a.side;
    const tone = rentTone(p, side);
    return (
      <span key={p.id} className="cluster">
        <span className="muted small">{[formatDate(p.paid_on), rentState(p, side), p.note].filter(Boolean).join(" · ")}</span>
        {money(toned(p.amount, a.currency, tone), tone)}
        {p.can_undo ? <Button type="button" variant="quiet" size="small" onClick={() => why(a, "Take this payment back?", `rent/${p.id}/undo/`, "Take it back", "Taken back.")}>Take it back</Button> : null}
      </span>
    );
  };

  return (
    <section aria-label={forBusiness ? "Places it runs" : "Run by a business"}>
      <header className="detail-section-head">
        <h3>{forBusiness ? "Places it runs" : "Run by a business"}</h3>
        <span className="cluster">
          <button type="button" className="link small" onClick={() => void showPlaceInfo("operated_by")}>What is this?</button>
          {view.count ? <Button type="button" variant="quiet" size="small" aria-pressed={shown} onClick={() => setShown((v) => !v)}>{shown ? <Eye size={16} aria-hidden /> : <EyeOff size={16} aria-hidden />} {shown ? "Hide amounts" : "Show amounts"}</Button> : null}
          {data.can?.offer ? <Button type="button" variant="secondary" size="small" onClick={offer}>Offer it</Button> : null}
        </span>
      </header>
      {view.results.length ? (
        <ul className="plain-list">
          {view.results.map((a) => (
            <li key={a.id}>
              <span>
                <strong>{forBusiness ? a.property.name : a.business.name}</strong> <span className="muted small">{operatorMeta(a, formatDate, forBusiness)}</span>
                <span className="muted small block">Repairs up to {money(amountText(a.repair_limit, a.currency))}{a.rent_amount ? <> · rent {money(amountText(a.rent_amount, a.currency))} {labelFor(a.rent_frequency).toLowerCase()}</> : null}{a.rent ? <> · still owed {money(amountText(a.rent.statement.arrears, a.currency))}</> : null}</span>
                {a.notes || a.end_reason ? <span className="muted small block">{[a.notes, a.end_reason].filter(Boolean).join(" · ")}</span> : null}
                {[...(a.rent?.payments || [])].reverse().slice(0, 5).map((p) => payment(a, p))}
              </span>
              <span className="cluster">
                <Status tone={TONES[a.status]}>{a.status_label}</Status>
                {Object.values(a.can).some(Boolean) ? (
                  <ActionMenu actions={[
                    { label: "Accept", hidden: !a.can.accept, onSelect: () => sure(a, "Accept this offer?", "accept/", "Accept", "Accepted.") },
                    { label: "Turn it down", hidden: !a.can.decline, onSelect: () => why(a, "Turn it down?", "decline/", "Turn it down", "Turned down.") },
                    { label: "Pay rent", hidden: !a.can.pay_rent, onSelect: () => void pay(a) },
                    { label: "Change the terms", hidden: !a.can.change, onSelect: () => change(a) },
                    { label: "Take the offer back", hidden: !a.can.withdraw, destructive: true, onSelect: () => sure(a, "Take the offer back?", "withdraw/", "Take it back", "Taken back.") },
                    { label: "End it", hidden: !a.can.end, destructive: true, onSelect: () => why(a, "End it?", "end/", "End it", "Ended.", "The business stops looking after it today.") },
                  ]} />
                ) : null}
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">{forBusiness ? "It doesn't run any property." : "No business runs it."}</p>}
      <Pager page={view} onChange={setPage} label="Agreement pages" />
    </section>
  );
}
