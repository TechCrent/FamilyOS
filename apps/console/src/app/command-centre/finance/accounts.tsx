"use client";

/**
 * A fund's accounts: who keeps each one, adding one and changing its keeper.
 */
import React from "react";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { CURRENCIES, withCurrent } from "@/lib/choices";
import { formatDate } from "@/lib/format";
import { ACCOUNT_KINDS, type FundAccount } from "@/lib/fundAccounts";
import { type Act, type Entity, type Who, fmt, label, send } from "./lib";

type Book = Entity & { accounts: FundAccount[]; holders?: Holder[] };
type Holder = { id: string | null; name: string | null; accounts: { id: string; name: string }[]; totals: { currency: string; amount: string }[] };
type Kept = { id: string; from: string | null; to: string | null; reason: string; status: string; immediate: boolean; differs: boolean; note: string;
  since: string; decided_at: string | null; balances: { name: string; currency: string; recorded: string; counted: string | null }[] };

/** The kind, unless the name already says it. */
const kindOf = (a: FundAccount) => (a.account_type === "other" || label(a.account_type) === a.name ? null : label(a.account_type));
const people = (rows: Who[]) => rows.map((c) => ({ value: c.id, label: c.name || c.id }));

/** Changing who keeps an account: used here and on the Permissions page. */
export function keeperFields(candidates: Who[], except?: string | null): FieldSpec[] {
  return [
    { name: "to_id", label: "New keeper", type: "select", required: true, options: people(candidates.filter((c) => c.id !== except)),
      help: "They become its keeper at once, and are asked to count the money." },
    { name: "reason", label: "Why", type: "textarea", required: true },
  ];
}
export const changeKeeper = (accountId: string, v: FormValues) =>
  send(`/accounts/${accountId}/keeper/`, "POST", { to_id: text(v, "to_id"), reason: text(v, "reason") });

const KINDS = [...ACCOUNT_KINDS, { value: "investment", label: "Investment" },
  { value: "credit", label: "Credit" }, { value: "liability", label: "Liability" }];

/** The accounts on a fund's Overview. `hide` masks a balance until the eye is pressed. */
export function FundAccounts({ d, act, base, shown, hide }: { d: Book; act: Act; base: string; shown: boolean; hide: (v: string) => string }) {
  const refresh = (done: string) => void act(async () => undefined, done);
  const candidates = () => send<{ candidates: Who[] }>(`${base}/roles/`, "GET").then((r) => r.candidates);

  /** Opens a form that needs the family's adults; a failure is shown on the page. */
  const withPeople = (open: (rows: Who[]) => void) => void act(async () => open(d.personal ? [] : await candidates()));

  const add = () => withPeople((rows) => void askForm({
    title: "Add an account", submitLabel: "Add account",
    fields: [
      { name: "name", label: "Name", type: "text", required: true },
      { name: "keeper_id", label: "Who keeps this money", type: "select", required: true, hidden: d.personal, options: people(rows), help: "The person who holds it. Only they can pay from it." },
      { name: "account_type", label: "Kind", type: "select", required: true, defaultValue: "bank", options: KINDS },
      { name: "currency", label: "Currency", type: "select", required: true, defaultValue: d.primary_currency, options: withCurrent(CURRENCIES, d.primary_currency) },
      { name: "institution_name", label: "Bank, provider or app", type: "text", help: "Needed when the kind is Other." },
      { name: "masked_reference", label: "Last 4 digits", type: "text", maxLength: 8, help: "Never the full account number." },
      { name: "opening_balance", label: "Opening balance", type: "money", currency: d.primary_currency, step: 0.01 },
    ],
    onSubmit: async (v) => {
      await send(`${base}/accounts/`, "POST", {
        name: text(v, "name"), account_type: text(v, "account_type"), currency: text(v, "currency").toUpperCase(), keeper_id: d.personal ? undefined : text(v, "keeper_id"),
        institution_name: text(v, "institution_name"), masked_reference: text(v, "masked_reference"), opening_balance: text(v, "opening_balance"),
      });
      refresh("Account added");
    },
  }));

  const change = (a: FundAccount) => withPeople((rows) => void askForm({
    title: `Who keeps ${a.name}?`, submitLabel: "Change keeper", fields: keeperFields(rows, a.keeper?.id),
    intro: a.keeper ? `${a.keeper.name} keeps it now. They'll be told, and so will the approvers.` : undefined,
    onSubmit: async (v) => { await changeKeeper(a.id, v); refresh("Keeper changed"); },
  }));

  const history = (a: FundAccount) => void act(async () => {
    const rows = await send<Kept[]>(`/accounts/${a.id}/hand-over/`, "GET");
    void askForm({ title: `Who has kept ${a.name}`, submitLabel: "Close", onSubmit: async () => undefined,
      fields: [{ name: "rows", label: "Newest first", type: "custom", render: () => <KeptList rows={rows} shown={shown} /> }] });
  });

  const mayAssign = d.access.manage && !d.personal;
  const row = (a: FundAccount) => (
    <tr key={a.id}>
      <td>{a.name}{" "}
        <span className="muted">{[kindOf(a), a.institution_name && a.institution_name !== a.name ? a.institution_name : null, a.masked_reference || null].filter(Boolean).join(" · ")}</span>
        {a.handover ? <span className="muted small block">{a.handover.immediate ? "Balance not confirmed yet" : `Being handed to ${a.handover.to}`}</span> : null}
      </td>
      <td className="muted">{d.personal ? "" : a.keeper ? `Kept by ${a.keeper.name}` : "No keeper yet"}{a.status !== "active" ? ` ${label(a.status)}` : ""}</td>
      <td style={{ textAlign: "right", whiteSpace: "nowrap" }}><strong aria-label={shown ? undefined : "Balance hidden"}>{hide(fmt(a.balance, a.currency))}</strong></td>
      <td>
        <ActionMenu label={`Actions for ${a.name}`} align="end" actions={[
          { label: a.keeper ? "Change keeper" : "Choose a keeper", hidden: !mayAssign || a.status === "closed", onSelect: () => change(a) },
          { label: "Who has kept it", hidden: d.personal, onSelect: () => history(a) },
        ]} />
      </td>
    </tr>
  );

  return (
    <>
      <div className="section-head"><h3>Accounts</h3>
        {d.access.manage ? <Button type="button" variant="secondary" size="small" onClick={add}>Add an account</Button> : null}
      </div>
      {d.accounts.length === 0 ? <p className="empty-line">No accounts yet.</p> : (
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 14 }}>
          <tbody>{d.accounts.map(row)}</tbody>
        </table>
      )}
      {d.holders?.length ? (
        <>
          <div className="section-head"><h3>Who holds what</h3></div>
          <ul className="plain-list">
            {d.holders.map((h) => (
              <li key={h.id || "none"}>
                <span><strong>{h.name || "No keeper yet"}</strong> <span className="muted small">{h.accounts.map((a) => a.name).join(", ")}</span></span>
                <strong className="num">{h.totals.map((t) => hide(fmt(t.amount, t.currency))).join(" · ")}</strong>
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </>
  );
}

function KeptList({ rows, shown }: { rows: Kept[]; shown: boolean }) {
  if (!rows.length) return <p className="muted">It hasn&apos;t changed hands.</p>;
  return (
    <ul className="plain-list">
      {rows.map((h) => (
        <li key={h.id}><span>
          <strong>{h.from ? `${h.from} to ${h.to}` : h.to}</strong> <span className="muted small">{formatDate(h.since)} · {
            h.status === "waiting" ? (h.immediate ? "balance not confirmed yet" : "not confirmed yet") : h.status === "cancelled" && h.immediate ? "balance never confirmed" : label(h.status).toLowerCase()}</span>
          <span className="muted small block">{h.reason}</span>
          {shown && h.status === "confirmed" ? (
            <span className="muted small block">{h.balances.map((b) => `${b.name}: ${fmt(b.counted ?? b.recorded, b.currency)}${
              b.counted !== null && b.counted !== b.recorded ? ` counted, ${fmt(b.recorded)} in the books` : ""}`).join(" · ")}</span>
          ) : null}
          {h.note ? <span className="muted small block">{h.note}</span> : null}
        </span></li>
      ))}
    </ul>
  );
}
