"use client";

/**
 * Investments in the console: a tab in
 * each book's workspace, an overview across every book the console may see, and one panel
 * per investment with everything, its history, and recording. The console fills in family
 * investments for members; each change is labelled and the member is asked to confirm it.
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { RecordDocuments } from "@/components/RecordDocuments";
import { API_BASE, authFetch } from "@/lib/api";
import { HOME_CURRENCY } from "@/lib/choices";
import { askForm } from "@/components/ui/ask";
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { list, text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { Status } from "@/components/ui/Status";
import { Pager } from "@/components/ui/Pager";
import { formatDate, formatDateTime } from "@/lib/format";
import { asPage, withPage, type Page } from "@/lib/paging";
import { ctx, fmt, send, today, type Act } from "./lib";
import { SearchSelect } from "@/components/ui/SearchSelect";

type Due = { date: string; what: "maturity" | "payout" | "lock_in"; amount: string | null };
export type InvRow = {
  id: string; reference: string; name: string; kind: string; kind_label: string; platform: string; book: string; book_id: string;
  shared_book: boolean; currency: string; amount_invested: string | null; capital: string | null; worth: string | null;
  return_kind: string; return_value: string | null; return_label: string; invested_on: string; status: string; status_label: string;
  next: Due | null; late: number | null; confirmation: "confirmed" | "unconfirmed" | "disputed"; risk: string;
};
type Activity = {
  id: string; kind: string; label: string; date: string; amount: string | null; account: string | null; gain: string | null; asset: string;
  quantity: string | null; price: string | null; tx_hash: string; note: string; reversed: boolean; rolled_into: string | null; by: string | null;
};
type InvDetail = InvRow & {
  kind_other: string; external_reference: string; paid_from: string | null; paid_from_outside: boolean; access: string; access_label: string;
  maturity_on: string | null; first_payout_on: string | null; payout_frequency: string; payout_amount: string | null; lock_in_until: string | null;
  expected_total: string | null; document_ids: string[]; notes: string | null; network: string; address: string; address_full: string | null;
  keys_kept: string | null; value: string | null; value_on: string | null; value_source: string; status_reason: string; recorded_by: string | null;
  recorded_by_console: boolean; confirmation_label: string; dispute_reason: string;
  investors: { person_id: string; name: string; amount: string | null; share: string | null }[];
  standing: { received: string; money_back: string; realised: string; expected_so_far: string | null; unrealised: string | null; late: Due[] } | null;
  holdings: { asset: string; quantity: string; cost: string }[];
  activity: Activity[];
  can: { manage: boolean; approve: boolean; confirm: boolean; record: boolean };
};
type HistoryRow = { at: string; by: string | null; label: string; summary: string | null };
type Book = { id: string; name: string; primary_currency: string; accounts?: { id: string; name: string; currency: string }[] };
type Analysis = {
  currencies: string[]; mixed_currencies: boolean;
  performance: { money_in: string; money_back: string; realised: string; unrealised: string; worth: string; gained: string; return_per_year: string | null };
  spread: Record<"kind" | "platform" | "investor" | "book", { label: string; value: string }[]>;
  by_month: { month: string; expected: string; actual: string }[];
  upcoming: (Due & { investment_id: string; name: string; book: string; currency: string })[];
  late: (Due & { investment_id: string; name: string; book: string; currency: string })[];
};

export const KINDS = [
  ["tbill", "Treasury bill or bond"], ["fixed_deposit", "Fixed deposit"], ["digital_asset", "Digital asset"], ["business_stake", "Business stake"],
  ["shares", "Shares and funds"], ["real_estate", "Real estate"], ["other", "Other"],
] as const;
const RETURNS = [["not_agreed", "Not agreed"], ["percent_year", "Percentage a year"], ["percent_total", "Percentage over the term"],
  ["amount", "Expected amount of profit"], ["profit_share", "Share of profits"]] as const;
const ACCESS = [["not_agreed", "Not agreed"], ["maturity", "On a maturity date"], ["payouts", "On payout dates"], ["lock_in", "Any time after a lock-in date"],
  ["on_request", "On request"]] as const;
const FREQUENCIES = [["", "Choose"], ["once", "Once"], ["monthly", "Monthly"], ["quarterly", "Quarterly"], ["yearly", "Yearly"]] as const;
const RISKS = [["", "Not set"], ["low", "Low"], ["medium", "Medium"], ["high", "High"]] as const;
const opts = (rows: readonly (readonly [string, string])[]) => rows.map(([value, label]) => ({ value, label }));
const DUE_WORDS: Record<Due["what"], string> = { maturity: "Matures", payout: "Payout due", lock_in: "Lock-in ends" };

const table = { width: "100%", borderCollapse: "collapse" as const, fontSize: 14 };
const num = { textAlign: "right" as const, whiteSpace: "nowrap" as const };

/** "2026-06" for six months before (or after) this month. */
function monthsFromNow(n: number) {
  const d = new Date();
  d.setDate(1);
  d.setMonth(d.getMonth() + n);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function dueText(d: Due | null, currency: string) {
  if (!d) return "No date set";
  return `${DUE_WORDS[d.what]} ${formatDate(d.date)}${d.amount ? ` · about ${fmt(d.amount, currency)}` : ""}`;
}

function confirmationStatus(r: InvRow) {
  if (r.confirmation === "unconfirmed") return <Status tone="warning">Not yet confirmed</Status>;
  if (r.confirmation === "disputed") return <Status tone="danger">Disputed</Status>;
  return null;
}

/** The fields that describe an investment, for adding one or completing what's missing. */
function detailFields(cur: string, platforms: string[], d?: InvDetail): FieldSpec[] {
  return [
    { name: "name", label: "Name", type: "text", required: true, defaultValue: d?.name, placeholder: "For example, 182-day T-bill Dec 2026" },
    { name: "kind", label: "Kind", type: "select", required: true, defaultValue: d?.kind || "tbill", options: opts(KINDS) },
    { name: "kind_other", label: "What it is (for Other)", type: "text", defaultValue: d?.kind_other },
    { name: "platform", label: "Where the money went", type: "text", required: true, defaultValue: d?.platform,
      help: "The bank, platform, business or person.", suggestions: platforms.map((p) => ({ value: p, label: p })) },
    { name: "external_reference", label: "Reference", type: "text", defaultValue: d?.external_reference, help: "Certificate, account, order or agreement number." },
    { name: "investors", label: "Who invested", type: "people", valueKey: "person_id", defaultValue: d?.investors.map((i) => i.person_id) },
    { name: "return_kind", label: "Expected return", type: "select", defaultValue: d?.return_kind || "not_agreed", options: opts(RETURNS) },
    { name: "return_value", label: "Rate, percentage or amount", type: "number", min: 0, step: 0.0001, defaultValue: d?.return_value ?? undefined,
      help: "A percentage for the rates and shares; an amount for expected profit." },
    { name: "access", label: "When the money can be taken", type: "select", defaultValue: d?.access || "not_agreed", options: opts(ACCESS) },
    { name: "maturity_on", label: "Maturity date", type: "date", defaultValue: d?.maturity_on ?? undefined },
    { name: "first_payout_on", label: "First payout date", type: "date", defaultValue: d?.first_payout_on ?? undefined },
    { name: "payout_frequency", label: "Payouts", type: "select", defaultValue: d?.payout_frequency || "", options: opts(FREQUENCIES) },
    { name: "payout_amount", label: "Each payout, about", type: "money", currency: cur, min: 0, step: 0.01, defaultValue: d?.payout_amount ?? undefined },
    { name: "lock_in_until", label: "Locked in until", type: "date", defaultValue: d?.lock_in_until ?? undefined },
    { name: "expected_total", label: "Expected back at the end", type: "money", currency: cur, min: 0, step: 0.01, defaultValue: d?.expected_total ?? undefined,
      help: "Worked out from the rate and dates when left empty." },
    { name: "risk", label: "Risk", type: "select", defaultValue: d?.risk || "", options: opts(RISKS) },
    { name: "network", label: "Network (digital assets)", type: "text", defaultValue: d?.network, placeholder: "For example, Bitcoin or Tron" },
    { name: "address", label: "Public address (digital assets)", type: "text", defaultValue: d?.address_full ?? undefined },
    { name: "keys_kept", label: "Where the keys are", type: "text", defaultValue: d?.keys_kept ?? undefined,
      help: "Only where they're kept, e.g. \"Recovery phrase in Ada's vault\". Never the keys themselves." },
    { name: "notes", label: "Notes", type: "textarea", defaultValue: d?.notes ?? undefined },
  ];
}

/** The form's fields for the server. The expected total goes only when typed or changed, so a new rate can recompute it. */
function detailBody(v: FormValues, before?: InvDetail) {
  const out: Record<string, unknown> = {};
  for (const k of ["name", "kind", "kind_other", "platform", "external_reference", "return_kind", "return_value", "access", "maturity_on", "first_payout_on",
    "payout_frequency", "payout_amount", "lock_in_until", "expected_total", "risk", "network", "address", "keys_kept", "notes"]) out[k] = text(v, k);
  out.investors = list(v, "investors").map((person_id) => ({ person_id }));
  const total = text(v, "expected_total");
  if (!total || (before && before.expected_total !== null && Number(total) === Number(before.expected_total))) delete out.expected_total;
  return out;
}

function usePlatforms() {
  const [platforms, setPlatforms] = useState<string[]>([]);
  useEffect(() => {
    void send<string[]>("/investments/platforms/", "GET").then(setPlatforms).catch(() => setPlatforms([]));
  }, []);
  return platforms;
}

/** A list of investments with page numbers; opens one in the panel below. */
function Register({ rows, onOpen, showBook }: { rows: InvRow[]; onOpen: (id: string) => void; showBook?: boolean }) {
  if (!rows.length) return <p className="empty-line">No investments here yet.</p>;
  return (
    <div className="ui-table-wrap">
      <table className="ui-table">
        <thead>
          <tr>
            <th scope="col">Investment</th>
            {showBook ? <th scope="col">Book</th> : null}
            <th scope="col" className="num">Still in</th>
            <th scope="col" className="num">Worth</th>
            <th scope="col">Expected return</th>
            <th scope="col">Next date</th>
            <th scope="col">Status</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td>
                <button type="button" className="link-button" onClick={() => onOpen(r.id)}>{r.name}</button>
                <span className="muted small block">{r.kind_label} · {r.platform} · since {formatDate(r.invested_on)} · {r.reference}</span>
              </td>
              {showBook ? <td>{r.book}</td> : null}
              <td className="num">{fmt(r.capital, r.currency)}</td>
              <td className="num">{fmt(r.worth, r.currency)}</td>
              <td>{r.return_label}</td>
              <td>{r.status === "active" ? dueText(r.next, r.currency) : "-"}{r.late ? <span className="block"><Status tone="danger">{r.late} late</Status></span> : null}</td>
              <td>{r.status !== "active" ? <Status tone="neutral">{r.status_label}</Status> : null} {confirmationStatus(r)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Everything about one investment: details, expected against actual, holdings, history, and what can be recorded. */
export function InvestmentPanel({ id, accounts, onChanged, onClose }: { id: string; accounts: { id: string; name: string; currency: string }[];
  onChanged: () => void; onClose: () => void }) {
  const [d, setD] = useState<InvDetail | null>(null);
  const [history, setHistory] = useState<HistoryRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const platforms = usePlatforms();

  const load = useCallback(async () => {
    try {
      const [detail, h] = await Promise.all([send<InvDetail>(`/investments/${id}/`, "GET"), send<HistoryRow[]>(`/investments/${id}/history/`, "GET")]);
      setD(detail);
      setHistory(h);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load the investment");
    }
  }, [id]);
  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  if (!d) return error ? <p className="ui-error" role="alert">{error}</p> : <p className="muted" role="status">Loading the investment</p>;
  const cur = d.currency;
  const sameCurrency = accounts.filter((a) => a.currency === cur);
  const accountField = (required: boolean, help?: string): FieldSpec => ({
    name: "account_id", label: "Account", type: "select", required, placeholder: required ? undefined : "Outside the books", help,
    defaultValue: required ? sameCurrency[0]?.id : undefined, options: sameCurrency.map((a) => ({ value: a.id, label: a.name })),
  });
  const done = async (message: string) => {
    setNotice(message);
    await load();
    onChanged();
  };
  const write = (title: string, submit: string, fields: FieldSpec[], body: (v: FormValues) => Record<string, unknown>, message: string, destructive = false) =>
    void askForm({
      title, submitLabel: submit, fields, destructive,
      onSubmit: async (v) => {
        await send(`/investments/${d.id}/records/`, "POST", body(v));
        await done(message);
      },
    });
  const dateField: FieldSpec = { name: "date", label: "Date", type: "date", required: true, defaultValue: today(), max: today() };
  const noteField: FieldSpec = { name: "note", label: "Note", type: "text" };
  const coin = d.kind === "digital_asset" || d.kind === "shares";

  const records: MenuAction[] = [
    { label: "Payout received", onSelect: () => write("Payout received", "Record payout", [
      { name: "amount", label: "Amount received", type: "money", currency: cur, required: true, min: 0, step: 0.01 }, accountField(true), dateField, noteField,
    ], (v) => ({ kind: "payout", amount: text(v, "amount"), account_id: text(v, "account_id"), date: text(v, "date"), note: text(v, "note") }), "Payout recorded") },
    { label: "Money taken out", onSelect: () => write("Money taken out", "Record", [
      { name: "amount", label: "Amount received", type: "money", currency: cur, required: true, min: 0, step: 0.01 },
      { name: "capital", label: "Of which, money that was put in", type: "money", currency: cur, min: 0, step: 0.01, help: `Up to ${fmt(d.capital, cur)}. The rest counts as gain.` },
      accountField(true), dateField, noteField,
    ], (v) => ({ kind: "withdrawal", amount: text(v, "amount"), capital: text(v, "capital"), account_id: text(v, "account_id"), date: text(v, "date"), note: text(v, "note") }), "Recorded") },
    { label: "Top-up", onSelect: () => write("Top-up", "Record top-up", [
      { name: "amount", label: "Amount added", type: "money", currency: cur, required: true, min: 0, step: 0.01 }, accountField(false), dateField, noteField,
    ], (v) => ({ kind: "top_up", amount: text(v, "amount"), account_id: text(v, "account_id"), date: text(v, "date"), note: text(v, "note") }), "Top-up recorded") },
    { label: "Valuation", onSelect: () => write("What it's worth now", "Record value", [
      { name: "amount", label: "Worth", type: "money", currency: cur, required: true, min: 0, step: 0.01 }, dateField,
      { name: "note", label: "Source", type: "text", help: "Where the price or value came from." },
    ], (v) => ({ kind: "valuation", amount: text(v, "amount"), date: text(v, "date"), note: text(v, "note") }), "Value recorded") },
    { label: "Matured", hidden: !(d.kind === "tbill" || d.kind === "fixed_deposit" || d.maturity_on), onSelect: () => write("Matured", "Record", [
      { name: "amount", label: "Amount received", type: "money", currency: cur, required: true, min: 0, step: 0.01, defaultValue: d.expected_total ?? undefined },
      accountField(true), dateField, noteField,
    ], (v) => ({ kind: "matured", amount: text(v, "amount"), account_id: text(v, "account_id"), date: text(v, "date"), note: text(v, "note") }), "Recorded as matured") },
    { label: "Matured and rolled over", hidden: !(d.kind === "tbill" || d.kind === "fixed_deposit" || d.maturity_on), onSelect: () => write("Roll over", "Roll over", [
      { name: "amount", label: "Amount at maturity", type: "money", currency: cur, required: true, min: 0, step: 0.01, defaultValue: d.expected_total ?? undefined },
      { name: "taken_out", label: "Part taken out", type: "money", currency: cur, min: 0, step: 0.01 }, accountField(false, "Needed only when part is taken out."),
      dateField, { name: "new_name", label: "Name of the new one", type: "text", defaultValue: d.name },
      { name: "new_maturity", label: "New maturity date", type: "date" }, noteField,
    ], (v) => ({ kind: "rolled_over", amount: text(v, "amount"), taken_out: text(v, "taken_out"), account_id: text(v, "account_id"), date: text(v, "date"),
      note: text(v, "note"), new: { name: text(v, "new_name"), maturity_on: text(v, "new_maturity"), access: text(v, "new_maturity") ? "maturity" : "on_request" } }),
    "Rolled over") },
    { label: "Bought", hidden: !coin, onSelect: () => write("Bought", "Record", [
      { name: "asset", label: "Coin or unit", type: "text", required: true, placeholder: "BTC" },
      { name: "quantity", label: "Quantity", type: "number", required: true, min: 0, step: 0.00000001 },
      { name: "amount", label: "Paid", type: "money", currency: cur, required: true, min: 0, step: 0.01 }, accountField(false), dateField,
      { name: "tx_hash", label: "Transaction hash", type: "text" }, noteField,
    ], (v) => ({ kind: "buy", asset: text(v, "asset"), quantity: text(v, "quantity"), amount: text(v, "amount"), account_id: text(v, "account_id"),
      date: text(v, "date"), tx_hash: text(v, "tx_hash"), note: text(v, "note") }), "Recorded") },
    { label: "Sold", hidden: !coin, onSelect: () => write("Sold", "Record", [
      { name: "asset", label: "Coin or unit", type: "text", required: true, defaultValue: d.holdings[0]?.asset },
      { name: "quantity", label: "Quantity", type: "number", required: true, min: 0, step: 0.00000001 },
      { name: "amount", label: "Received", type: "money", currency: cur, required: true, min: 0, step: 0.01 }, accountField(true), dateField, noteField,
    ], (v) => ({ kind: "sell", asset: text(v, "asset"), quantity: text(v, "quantity"), amount: text(v, "amount"), account_id: text(v, "account_id"),
      date: text(v, "date"), note: text(v, "note") }), "Recorded; gain worked out first in, first out") },
    { label: "Moved between wallets", hidden: !coin, onSelect: () => write("Moved", "Record", [
      { name: "asset", label: "Coin or unit", type: "text", required: true, defaultValue: d.holdings[0]?.asset },
      { name: "quantity", label: "Quantity", type: "number", min: 0, step: 0.00000001 },
      { name: "note", label: "From where to where", type: "text", required: true }, { name: "tx_hash", label: "Transaction hash", type: "text" }, dateField,
    ], (v) => ({ kind: "move", asset: text(v, "asset"), quantity: text(v, "quantity"), note: text(v, "note"), tx_hash: text(v, "tx_hash"), date: text(v, "date") }), "Recorded") },
    { label: "Fee", onSelect: () => write("Fee", "Record fee", [
      { name: "amount", label: "Fee", type: "money", currency: cur, required: true, min: 0, step: 0.01 }, dateField, noteField,
    ], (v) => ({ kind: "fee", amount: text(v, "amount"), date: text(v, "date"), note: text(v, "note") }), "Fee recorded") },
    { label: "Write off", destructive: true, hidden: d.shared_book && !d.can.approve, onSelect: () => write("Write off", "Write off", [
      { name: "note", label: "Why is it lost?", type: "textarea", required: true }, dateField,
    ], (v) => ({ kind: "written_off", note: text(v, "note"), date: text(v, "date") }), "Written off", true) },
  ];

  function edit() {
    void askForm({
      title: `Complete ${d!.name}`, submitLabel: "Save",
      intro: d!.shared_book ? "Changes you make here are labelled as yours, and the people who invested are asked to confirm them." : undefined,
      fields: detailFields(cur, platforms, d!),
      onSubmit: async (v) => {
        await send(`/investments/${d!.id}/`, "PATCH", detailBody(v, d!));
        await done("Saved");
      },
    });
  }

  function reverse(a: Activity) {
    void askForm({
      title: `Reverse "${a.label}" of ${formatDate(a.date)}`, submitLabel: "Reverse", destructive: true,
      fields: [{ name: "note", label: "Why?", type: "textarea", required: true }],
      onSubmit: async (v) => {
        await send(`/investments/${d!.id}/records/`, "POST", { kind: "reversal", activity_id: a.id, note: text(v, "note") });
        await done("Reversed");
      },
    });
  }

  const st = d.standing;
  return (
    <section className="investment-panel" aria-label={`Investment ${d.name}`} style={{ borderTop: "1px solid var(--line)", marginTop: 16, paddingTop: 12 }}>
      <div className="section-head">
        <h3>{d.name} <span className="muted small">{d.reference}</span></h3>
        <div className="cluster">
          {d.can.manage ? <Button type="button" size="small" variant="secondary" onClick={edit}>Complete details</Button> : null}
          {d.can.record ? <ActionMenu label="Record" actions={records} align="end" /> : null}
          <Button type="button" size="small" variant="quiet" onClick={onClose}>Close</Button>
        </div>
      </div>
      {error ? <p role="alert" className="notice notice-error">{error}</p> : null}
      {notice ? <p role="status" className="notice notice-done">{notice}</p> : null}
      {d.confirmation !== "confirmed" ? (
        <p className="private-note">{d.confirmation === "disputed" ? `Disputed by the investor: ${d.dispute_reason}` : `Recorded by ${d.recorded_by}, not yet confirmed by the people who invested.`}</p>
      ) : null}
      <div className="figures four">
        <div className="figure"><p className="figure-label">Put in</p><p className="figure-value num">{fmt(d.amount_invested, cur)}</p><p className="figure-note">since {formatDate(d.invested_on)}</p></div>
        <div className="figure"><p className="figure-label">Still in</p><p className="figure-value num">{fmt(d.capital, cur)}</p><p className="figure-note">{d.status_label}</p></div>
        <div className="figure"><p className="figure-label">Back so far</p><p className="figure-value num">{fmt(st ? Number(st.received) + Number(st.money_back) : null, cur)}</p>
          <p className="figure-note">{st?.expected_so_far ? `${fmt(st.expected_so_far, cur)} return expected by now` : "No expected figure"}</p></div>
        <div className="figure"><p className="figure-label">Worth</p><p className="figure-value num">{fmt(d.worth, cur)}</p>
          <p className="figure-note">{d.value_on ? `valued ${formatDate(d.value_on)}${d.value_source ? `, ${d.value_source}` : ""}` : "at cost"}</p></div>
      </div>
      {st?.late.length ? (
        <p className="notice notice-error" role="status">
          {st.late.map((x) => `${DUE_WORDS[x.what]} ${formatDate(x.date)}${x.amount ? ` (about ${fmt(x.amount, cur)})` : ""}: nothing recorded yet`).join(". ")}.
        </p>
      ) : null}
      <dl className="inv-facts">
        <dt>Kind</dt><dd>{d.kind_label}</dd>
        <dt>Where the money went</dt><dd>{d.platform}{d.external_reference ? ` · ${d.external_reference}` : ""}</dd>
        <dt>Book</dt><dd>{d.book}</dd>
        <dt>Paid from</dt><dd>{d.paid_from_outside ? "Outside the books" : d.paid_from}</dd>
        <dt>Who invested</dt><dd>{d.investors.map((i) => `${i.name}${i.amount ? ` ${fmt(i.amount, cur)}` : ""}${i.share ? ` (${i.share}%)` : ""}`).join(", ") || "Nobody tagged"}</dd>
        <dt>Expected return</dt><dd>{d.return_label}{d.expected_total ? ` · ${fmt(d.expected_total, cur)} expected back at the end` : ""}</dd>
        <dt>When the money can be taken</dt>
        <dd>{d.access_label}{d.maturity_on ? ` · matures ${formatDate(d.maturity_on)}` : ""}{d.first_payout_on ? ` · payouts ${d.payout_frequency || "once"} from ${formatDate(d.first_payout_on)}${d.payout_amount ? `, about ${fmt(d.payout_amount, cur)}` : ""}` : ""}{d.lock_in_until ? ` · locked in until ${formatDate(d.lock_in_until)}` : ""}</dd>
        <dt>Next</dt><dd>{d.status === "active" ? dueText(d.next, cur) : d.status_reason || d.status_label}</dd>
        {d.risk ? <><dt>Risk</dt><dd>{d.risk}</dd></> : null}
        {d.network || d.address ? <><dt>Network</dt><dd>{d.network}{d.address ? ` · ${d.address}` : ""}</dd></> : null}
        {d.keys_kept ? <><dt>Keys</dt><dd>{d.keys_kept}</dd></> : null}
        <dt>Recorded by</dt><dd>{d.recorded_by}</dd>
        {d.notes ? <><dt>Notes</dt><dd>{d.notes}</dd></> : null}
      </dl>
      {d.holdings.length ? (
        <>
          <h4>Held now</h4>
          <table style={table}><tbody>{d.holdings.map((h) => <tr key={h.asset}><td>{h.asset}</td><td style={num}>{h.quantity}</td><td style={num}>cost {fmt(h.cost, cur)}</td></tr>)}</tbody></table>
        </>
      ) : null}
      <h4>Records</h4>
      <table style={table}>
        <tbody>
          {[...d.activity].reverse().map((a) => (
            <tr key={a.id} style={{ borderTop: "1px solid var(--line)", opacity: a.reversed ? 0.6 : 1 }}>
              <td>{formatDate(a.date)}</td>
              <td>
                {a.label}{a.asset ? ` ${a.quantity ?? ""} ${a.asset}` : ""}{a.reversed ? " (reversed)" : ""}
                <span className="muted small block">{[a.account, a.note, a.tx_hash ? `tx ${a.tx_hash.slice(0, 10)}…` : null, a.by].filter(Boolean).join(" · ")}</span>
              </td>
              <td style={num}>{fmt(a.amount, cur)}{a.gain && Number(a.gain) !== 0 ? <span className={`block small money-${Number(a.gain) > 0 ? "in" : "out"}`}>{Number(a.gain) > 0 ? "gain " : "loss "}{fmt(Math.abs(Number(a.gain)), cur)}</span> : null}</td>
              <td style={{ whiteSpace: "nowrap" }}>
                {d.can.manage && !a.reversed && !["invested", "reversal", "rolled_over"].includes(a.kind) ? (
                  <Button type="button" size="small" variant="quiet" onClick={() => reverse(a)}>Reverse</Button>
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {/* Certificates, statements, proof of payment. */}
      <RecordDocuments recordType="Investment" recordId={id} />
      <details style={{ marginTop: 8 }}>
        <summary>History ({history.length})</summary>
        <ul className="ledger">
          {history.map((h, i) => <li key={i}><span className="ledger-main"><span className="ledger-title">{h.label}</span><span className="ledger-meta">{formatDateTime(h.at)} · {h.by}{h.summary ? ` · ${h.summary}` : ""}</span></span></li>)}
        </ul>
      </details>
    </section>
  );
}

function usePagedRegister(path: string) {
  // A new search or filter starts again at page 1.
  const [at, setAt] = useState({ path, page: 1 });
  const page = at.path === path ? at.page : 1;
  const setPage = useCallback((n: number) => setAt({ path, page: n }), [path]);
  const [data, setData] = useState<Page<InvRow> | null>(null);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let live = true;
    void send<unknown>(withPage(path, page), "GET").then((r) => live && setData(asPage<InvRow>(r as Page<InvRow> | InvRow[], page))).catch(() => live && setData(null));
    return () => { live = false; };
  }, [path, page, version]);
  return { data, setPage, reload: () => setVersion((v) => v + 1) };
}

function addInvestment(book: Book, platforms: string[], after: (id: string) => void) {
  const cur = book.primary_currency;
  void askForm({
    title: `Add an investment to ${book.name}`, submitLabel: "Add investment",
    intro: "Recorded here for the family: the people you tag as having invested are told and asked to confirm it.",
    fields: [
      ...detailFields(cur, platforms).slice(0, 6),
      { name: "amount", label: "Amount invested", type: "money", currency: cur, required: true, min: 0, step: 0.01 },
      { name: "invested_on", label: "Date invested", type: "date", required: true, defaultValue: today(), max: today() },
      { name: "paid_from_id", label: "Paid from", type: "select", placeholder: "Outside the books", options: (book.accounts || []).map((a) => ({ value: a.id, label: `${a.name} (${a.currency})` })) },
      { name: "asset", label: "Coin or unit bought (digital assets, shares)", type: "text", placeholder: "BTC" },
      { name: "quantity", label: "Quantity bought", type: "number", min: 0, step: 0.00000001 },
      ...detailFields(cur, platforms).slice(6),
    ],
    onSubmit: async (v) => {
      const made = await send<{ id: string }>(`/entities/${book.id}/investments/`, "POST", {
        ...detailBody(v), amount: text(v, "amount"), invested_on: text(v, "invested_on"), paid_from_id: text(v, "paid_from_id"),
        asset: text(v, "asset"), quantity: text(v, "quantity"),
      });
      after(made.id);
    },
  });
}

/** The Investments tab of a book's workspace. */
export function BookInvestments({ book, canManage, act, base }: { book: Book; canManage: boolean; act: Act; base: string }) {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("active");
  const [open, setOpen] = useState<string | null>(null);
  const platforms = usePlatforms();
  const path = `${base}/investments/?${new URLSearchParams({ ...(q ? { q } : {}), ...(status ? { status } : {}) }).toString()}`;
  const reg = usePagedRegister(path);
  const year = new Date().getFullYear();
  return (
    <div>
      <div className="section-head">
        <h3>Investments</h3>
        <div className="cluster">
          <a className="ui-btn quiet small" href="#" onClick={(e) => { e.preventDefault(); void downloadTax(book.id, year); }}>Tax summary {year} (CSV)</a>
          {canManage ? <Button type="button" variant="secondary" size="small" onClick={() => addInvestment(book, platforms, (id) => { void act(async () => undefined, "Investment added"); reg.reload(); setOpen(id); })}>Add an investment</Button> : null}
        </div>
      </div>
      <div className="cluster" style={{ marginBottom: 8 }}>
        <input className="ui-input" type="search" placeholder="Search by name, place or reference" aria-label="Search investments" value={q} onChange={(e) => setQ(e.target.value)} />
        <SearchSelect className="ui-input" aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="active">Active</option><option value="closed">Closed</option><option value="written_off">Written off</option><option value="">All</option>
        </SearchSelect>
      </div>
      {!reg.data ? <p className="muted" role="status">Loading investments</p> : (
        <>
          <Register rows={reg.data.results} onOpen={setOpen} />
          <Pager page={reg.data} onChange={reg.setPage} />
        </>
      )}
      {open ? <InvestmentPanel key={open} id={open} accounts={book.accounts || []} onChanged={reg.reload} onClose={() => setOpen(null)} /> : null}
    </div>
  );
}

async function downloadTax(bookId: string, year: number) {
  const { token, familyGroupId } = ctx();
  const res = await authFetch(`${API_BASE}/finance/entities/${bookId}/investments/tax/?as=csv&year=${year}`, {
    headers: { ...(familyGroupId ? { "X-Family-Group-ID": familyGroupId } : {}) },
  });
  if (!res.ok) return;
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = `investments-${year}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

function Bars({ rows, currency }: { rows: { label: string; value: string }[]; currency: string }) {
  const max = Math.max(1, ...rows.map((r) => Number(r.value)));
  if (!rows.length) return <p className="muted small">Nothing yet.</p>;
  return (
    <ul className="spread-bars" style={{ listStyle: "none", padding: 0, margin: 0 }}>
      {rows.slice(0, 8).map((r) => (
        <li key={r.label} style={{ display: "grid", gridTemplateColumns: "minmax(90px, 1fr) 2fr auto", gap: 8, alignItems: "center", padding: "4px 0" }}>
          <span>{r.label}</span>
          <span aria-hidden style={{ height: 8, borderRadius: 4, background: "var(--line)" }}>
            <span style={{ display: "block", height: 8, borderRadius: 4, width: `${(Number(r.value) / max) * 100}%`, background: "var(--accent, #52B788)" }} />
          </span>
          <span className="num small">{fmt(r.value, currency)}</span>
        </li>
      ))}
    </ul>
  );
}

/** Every investment the console may see, across books (§8). */
export function InvestmentsOverview({ books }: { books: Book[] }) {
  const [filters, setFilters] = useState({ q: "", kind: "", status: "active", book: "", confirmation: "", from: "", to: "" });
  const [open, setOpen] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [taxBook, setTaxBook] = useState("");
  const [taxYear, setTaxYear] = useState(String(new Date().getFullYear()));
  const [tax, setTax] = useState<{ rows: { date: string; investment: string; what: string; currency: string; amount: string }[]; totals: Record<string, string>; net: string; note: string } | null>(null);
  const [fullBooks, setFullBooks] = useState<Record<string, Book>>({});
  const platforms = usePlatforms();
  const query = new URLSearchParams(Object.entries(filters).filter(([, v]) => v)).toString();
  const reg = usePagedRegister(`/investments/?${query}`);

  useEffect(() => {
    void send<Analysis>(`/investments/analysis/?${query}`, "GET").then(setAnalysis).catch(() => setAnalysis(null));
  }, [query, reg.data]);
  useEffect(() => {
    if (!taxBook) return;
    void send<typeof tax>(`/entities/${taxBook}/investments/tax/?year=${taxYear}`, "GET").then(setTax).catch(() => setTax(null));
  }, [taxBook, taxYear]);
  const needBook = useCallback(async (id: string) => {
    if (fullBooks[id]) return fullBooks[id];
    const b = await send<Book>(`/entities/${id}/`, "GET");
    setFullBooks((m) => ({ ...m, [id]: b }));
    return b;
  }, [fullBooks]);
  const openRow = reg.data?.results.find((r) => r.id === open);
  useEffect(() => {
    if (openRow) void Promise.resolve().then(() => needBook(openRow.book_id));
  }, [openRow, needBook]);

  const cur = analysis?.currencies[0] || books[0]?.primary_currency || HOME_CURRENCY;
  const p = analysis?.performance;
  const set = (k: keyof typeof filters) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setFilters((f) => ({ ...f, [k]: e.target.value }));
  const exportUrl = useMemo(() => `/investments/export.csv?${query}`, [query]);

  async function exportCsv() {
    const { token, familyGroupId } = ctx();
    const res = await authFetch(`${API_BASE}/finance${exportUrl}`, {
      headers: { ...(familyGroupId ? { "X-Family-Group-ID": familyGroupId } : {}) },
    });
    if (!res.ok) return;
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = "investments.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="investments-overview">
      <div className="section-head">
        <h2>Investments</h2>
        <div className="cluster">
          <Button type="button" size="small" variant="quiet" onClick={() => void exportCsv()}>Export the register (CSV)</Button>
          {books.length ? (
            <SearchSelect className="ui-input" aria-label="Add an investment to" value="" onChange={(e) => {
              const id = e.target.value;
              if (id) void needBook(id).then((b) => addInvestment(b, platforms, (made) => { reg.reload(); setOpen(made); }));
            }}>
              <option value="">Add an investment to…</option>
              {books.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </SearchSelect>
          ) : null}
        </div>
      </div>

      {p ? (
        <section className="figures four" aria-label="Performance">
          <div className="figure"><p className="figure-label">Money put in</p><p className="figure-value num">{fmt(p.money_in, cur)}</p></div>
          <div className="figure"><p className="figure-label">Money back</p><p className="figure-value num">{fmt(p.money_back, cur)}</p><p className="figure-note">payouts and money taken out</p></div>
          <div className="figure"><p className="figure-label">Gains</p><p className="figure-value num">{fmt(p.realised, cur)}</p><p className="figure-note">realised · {fmt(p.unrealised, cur)} not yet taken</p></div>
          <div className="figure"><p className="figure-label">Return a year</p><p className="figure-value num">{p.return_per_year ? `${p.return_per_year}%` : "-"}</p><p className="figure-note">worth now {fmt(p.worth, cur)}</p></div>
        </section>
      ) : null}
      {analysis?.mixed_currencies ? <p className="muted small">Totals add up amounts in {analysis.currencies.join(", ")} without converting them; filter by book for exact figures.</p> : null}

      <div className="cluster" style={{ margin: "12px 0" }} role="search" aria-label="Filter investments">
        <input className="ui-input" type="search" placeholder="Search" aria-label="Search" value={filters.q} onChange={set("q")} />
        <SearchSelect className="ui-input" aria-label="Kind" value={filters.kind} onChange={set("kind")}><option value="">Every kind</option>{KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</SearchSelect>
        <SearchSelect className="ui-input" aria-label="Book" value={filters.book} onChange={set("book")}><option value="">Every book</option>{books.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</SearchSelect>
        <SearchSelect className="ui-input" aria-label="Status" value={filters.status} onChange={set("status")}><option value="active">Active</option><option value="closed">Closed</option><option value="written_off">Written off</option><option value="">All</option></SearchSelect>
        <SearchSelect className="ui-input" aria-label="Confirmation" value={filters.confirmation} onChange={set("confirmation")}><option value="">Confirmed or not</option><option value="unconfirmed">Not yet confirmed</option><option value="disputed">Disputed</option></SearchSelect>
        <label className="small">From <input className="ui-input" type="date" value={filters.from} onChange={set("from")} /></label>
        <label className="small">To <input className="ui-input" type="date" value={filters.to} onChange={set("to")} /></label>
      </div>

      {!reg.data ? <p className="muted" role="status">Loading investments</p> : (
        <>
          <Register rows={reg.data.results} onOpen={setOpen} showBook />
          <Pager page={reg.data} onChange={reg.setPage} />
        </>
      )}
      {open ? <InvestmentPanel key={open} id={open} accounts={(openRow && fullBooks[openRow.book_id]?.accounts) || []} onChanged={reg.reload} onClose={() => setOpen(null)} /> : null}

      {analysis ? (
        <div className="finance-grid" style={{ marginTop: 16 }}>
          <section aria-label="Dates money can be taken">
            <div className="section-head"><h3>Dates money can be taken</h3></div>
            {analysis.late.length ? (
              <ul className="ledger">
                {analysis.late.map((x) => (
                  <li key={`${x.investment_id}-${x.date}-${x.what}`}>
                    <span className="ledger-main"><span className="ledger-title">{x.name}</span><span className="ledger-meta">{DUE_WORDS[x.what]} {formatDate(x.date)} · {x.book}</span></span>
                    <Status tone="danger">Late</Status>
                  </li>
                ))}
              </ul>
            ) : null}
            {analysis.upcoming.length ? (
              <ul className="ledger">
                {analysis.upcoming.slice(0, 6).map((x) => (
                  <li key={`${x.investment_id}-${x.date}-${x.what}`}>
                    <span className="ledger-main"><span className="ledger-title">{x.name}</span><span className="ledger-meta">{DUE_WORDS[x.what]} {formatDate(x.date)} · {x.book}</span></span>
                    <span className="ledger-amount num">{x.amount ? fmt(x.amount, x.currency) : ""}</span>
                  </li>
                ))}
              </ul>
            ) : <p className="empty-line">No dates in the next year.</p>}
          </section>
          <section aria-label="Expected against actual">
            <div className="section-head"><h3>Expected against actual</h3></div>
            {analysis.by_month.length ? (
              <table style={table}>
                <thead><tr><th>Month</th><th style={num}>Expected</th><th style={num}>Came in</th></tr></thead>
                <tbody>
                  {analysis.by_month.filter((m) => m.month >= monthsFromNow(-6) && m.month <= monthsFromNow(6)).map((m) => (
                    <tr key={m.month} style={{ borderTop: "1px solid var(--line)" }}>
                      <td>{new Date(`${m.month}-01T00:00:00`).toLocaleDateString("en-GB", { month: "long", year: "numeric" })}</td>
                      <td style={num}>{fmt(m.expected, cur)}</td>
                      <td style={num} className={Number(m.actual) < Number(m.expected) && m.month < today().slice(0, 7) ? "money-out" : undefined}>{fmt(m.actual, cur)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : <p className="empty-line">Nothing expected or received yet.</p>}
          </section>
          {(["kind", "platform", "investor", "book"] as const).map((k) => (
            <section key={k} aria-label={`Spread by ${k}`}>
              <div className="section-head"><h3>By {k === "platform" ? "where the money went" : k}</h3></div>
              <Bars rows={analysis.spread[k]} currency={cur} />
            </section>
          ))}
        </div>
      ) : null}

      <section aria-label="Yearly tax summary" style={{ marginTop: 16 }}>
        <div className="section-head">
          <h3>Yearly tax summary</h3>
          <div className="cluster">
            <SearchSelect className="ui-input" aria-label="Book for the tax summary" value={taxBook} onChange={(e) => setTaxBook(e.target.value)}>
              <option value="">Choose a book</option>{books.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </SearchSelect>
            <input className="ui-input" aria-label="Year" type="number" min={2000} max={2100} value={taxYear} onChange={(e) => setTaxYear(e.target.value)} style={{ width: 96 }} />
            {taxBook ? <Button type="button" size="small" variant="quiet" onClick={() => void downloadTax(taxBook, Number(taxYear))}>Download CSV</Button> : null}
          </div>
        </div>
        {tax ? (
          <>
            <table style={table}>
              <tbody>
                {tax.rows.map((r, i) => <tr key={i} style={{ borderTop: "1px solid var(--line)" }}><td>{formatDate(r.date)}</td><td>{r.investment}</td><td>{r.what}</td><td style={num}>{fmt(r.amount, r.currency)}</td></tr>)}
              </tbody>
            </table>
            {!tax.rows.length ? <p className="empty-line">Nothing received in {taxYear}.</p> : null}
            <p className="small">Payouts {fmt(tax.totals.income)} · gains {fmt(tax.totals.gain)} · losses {fmt(tax.totals.loss)} · <strong>net {fmt(tax.net)}</strong></p>
            <p className="muted small">{tax.note}</p>
          </>
        ) : <p className="muted small">Choose a book to see what its investments brought in during the year.</p>}
      </section>
    </div>
  );
}
