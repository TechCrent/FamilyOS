"use client";

/**
 * A fund's accounts: who keeps each one, multi-accounts and their places, adding one and changing its keeper.
 */
import React from "react";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { MoneyInput } from "@/components/ui/MoneyInput";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { CURRENCIES, withCurrent } from "@/lib/choices";
import { formatDate } from "@/lib/format";
import { PLACE_KINDS, keptWords, placeBody, placesProblem, type FundAccount, type PlaceDraft } from "@/lib/fundAccounts";
import { isPlaceBook } from "@/lib/placeBooks";
import { askChange, askEdit } from "./changes";
import { type Act, type Entity, type Who, fmt, label, send } from "./lib";
import { chargesUnchanged, accountChargeBody, accountRateFields, providerFields, providerOptions, providersFor, providerToSend } from "./providerFields";
import type { ProviderList } from "@/lib/charges";

type Book = Entity & { accounts: FundAccount[]; holders?: Holder[] };
type Holder = { id: string | null; name: string | null; accounts: { id: string; name: string }[]; totals: { currency: string; amount: string }[] };
type Kept = { id: string; from: string | null; to: string | null; reason: string; status: string; immediate: boolean; differs: boolean; note: string;
  since: string; decided_at: string | null; balances: { name: string; currency: string; recorded: string; counted: string | null }[] };

/** The kind, unless the name already says it. */
const kindOf = (a: FundAccount) => (a.account_type === "other" || label(a.account_type) === a.name ? null : label(a.account_type));
const people = (rows: Who[]) => rows.map((c) => ({ value: c.id, label: c.name || c.id }));
const readPlaces = (v: string): PlaceDraft[] => (v ? JSON.parse(v) as PlaceDraft[] : []);

export type Adults = { candidates: Who[]; holder_candidates: Who[] };
const byRelative = (v: FormValues) => v.how === "relative";
const readIds = (v: unknown): string[] => (v ? JSON.parse(String(v)) as string[] : []);

function RecordersField({ rows, value, onChange }: { rows: Who[]; value: string; onChange: (value: string) => void }) {
  const chosen = readIds(value);
  return (
    <fieldset style={{ border: 0, margin: 0, padding: 0 }}>
      <legend className="field-label" style={{ marginBottom: 6 }}>Who records it</legend>
      <div style={{ maxHeight: 220, overflowY: "auto" }}>
        {rows.map((r) => (
          <label key={r.id} className="check" style={{ display: "flex" }}>
            <input type="checkbox" checked={chosen.includes(r.id)}
              onChange={(e) => onChange(JSON.stringify(e.target.checked ? [...chosen, r.id] : chosen.filter((x) => x !== r.id)))} />
            <span>{r.name || r.id}</span>
          </label>
        ))}
      </div>
      <p className="muted small" style={{ margin: "6px 0 0" }}>Any one of them can record its money. The others are told when money goes out.</p>
    </fieldset>
  );
}

/** Who has an account's money: a keeper who uses the app, or a relative who doesn't and the people who record it for them. */
function holdingFields(rows: Adults, keeper: { label: string; help: string; except?: string | null }, now?: FundAccount): FieldSpec[] {
  return [
    { name: "how", label: "Who has this money", type: "select", required: true, defaultValue: now?.held_by ? "relative" : "app",
      options: [{ value: "app", label: "Someone who uses the app" }, { value: "relative", label: "Someone who doesn't use the app" }] },
    { name: "keeper_id", label: keeper.label, type: "select", required: true, when: (v) => !byRelative(v),
      options: people(rows.candidates.filter((c) => c.id !== keeper.except)), help: keeper.help },
    { name: "held_by_id", label: "Who holds it", type: "select", required: true, when: byRelative, defaultValue: now?.held_by?.id, options: people(rows.holder_candidates) },
    { name: "recorder_ids", label: "Who records it", type: "custom", when: byRelative, defaultValue: JSON.stringify((now?.recorders || []).map((r) => r.id)),
      render: (value, onChange) => <RecordersField rows={rows.candidates} value={value} onChange={onChange} /> },
  ];
}

function holdingBody(v: FormValues): { keeper_id?: string; held_by_id?: string; recorder_ids?: string[] } {
  if (!byRelative(v)) return { keeper_id: text(v, "keeper_id") };
  const recorder_ids = readIds(v.recorder_ids);
  if (!recorder_ids.length) throw new Error("Choose at least one person to record it.");
  return { held_by_id: text(v, "held_by_id"), recorder_ids };
}

/** Changing who has an account's money, or who records it: used here and on the Permissions page. */
export function keeperFields(rows: Adults, now?: FundAccount): FieldSpec[] {
  return [
    ...holdingFields(rows, { label: "New keeper", help: "They become its keeper at once, and are asked to count the money.", except: now?.held_by ? null : now?.keeper?.id }, now),
    { name: "reason", label: "Why", type: "textarea", required: true },
  ];
}
export async function changeKeeper(accountId: string, v: FormValues) {
  const { keeper_id, ...held } = holdingBody(v);
  return send(`/accounts/${accountId}/keeper/`, "POST", { to_id: keeper_id, ...held, reason: text(v, "reason") });
}

/** The places of a new multi-account, one line each. */
function PlacesField({ value, onChange, providers }: { value: string; onChange: (value: string) => void; providers: { value: string; label: string }[] }) {
  const rows = readPlaces(value);
  const save = (next: PlaceDraft[]) => onChange(JSON.stringify(next));
  const set = (i: number, change: Partial<PlaceDraft>) => save(rows.map((r, n) => (n === i ? { ...r, ...change } : r)));
  return (
    <div role="group" aria-label="Where it's kept">
      <p className="field-label" style={{ margin: "0 0 6px" }}>Where it&apos;s kept</p>
      {rows.map((r, i) => (
        <div key={i} className="cluster" style={{ marginBottom: 8 }}>
          <select aria-label={`Place ${i + 1}: kind`} value={r.type} onChange={(e) => set(i, { type: e.target.value })}>
            {PLACE_KINDS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
          </select>
          <input aria-label={`Place ${i + 1}: name`} value={r.name} placeholder={r.type === "other" ? "Name, e.g. a fintech app" : "Name (optional)"}
            onChange={(e) => set(i, { name: e.target.value })} />
          {providers.length ? (
            <select aria-label={`Place ${i + 1}: bank or network`} value={r.provider_id || ""} onChange={(e) => set(i, { provider_id: e.target.value })}>
              <option value="">Bank or network</option>
              {providers.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          ) : null}
          <MoneyInput aria-label={`Place ${i + 1}: opening balance`} value={r.opening} placeholder="Opening balance" style={{ width: 130 }}
            onChange={(opening) => set(i, { opening })} />
          {rows.length > 1 ? <Button type="button" variant="quiet" size="small" onClick={() => save(rows.filter((_, n) => n !== i))}>Remove</Button> : null}
        </div>
      ))}
      <Button type="button" variant="secondary" size="small" onClick={() => save([...rows, { type: "bank", name: "", opening: "" }])}>Add another place</Button>
    </div>
  );
}

const KINDS = [...PLACE_KINDS, { value: "multi", label: "Multi-account (kept in more than one place)" }, { value: "investment", label: "Investment" },
  { value: "credit", label: "Credit" }, { value: "liability", label: "Liability" }];
const single = (v: FormValues) => v.account_type !== "multi";

/** The accounts on a fund's Overview. `hide` masks a balance until the eye is pressed. */
export function FundAccounts({ d, act, base, shown, hide }: { d: Book; act: Act; base: string; shown: boolean; hide: (v: string) => string }) {
  const refresh = (done: string) => void act(async () => undefined, done);
  const nobody: Adults = { candidates: [], holder_candidates: [] };

  /** Opens a form that needs the family's adults; a failure is shown on the page. */
  const withPeople = (open: (rows: Adults) => void) => void act(async () => open(d.personal ? nobody : await send<Adults>(`${base}/roles/`, "GET")));

  const add = () => withPeople(async (rows) => {
    const list = await providersFor(d.id);
    void askForm({
    title: "Add an account", submitLabel: "Add account",
    fields: [
      { name: "name", label: "Name", type: "text", required: true },
      ...(d.personal ? [] : holdingFields(rows, { label: "Who keeps this money", help: "The person who holds it. Only they can pay from it." })),
      { name: "account_type", label: "Kind", type: "select", required: true, defaultValue: "bank", options: KINDS },
      { name: "currency", label: "Currency", type: "select", required: true, defaultValue: d.primary_currency, options: withCurrent(CURRENCIES, d.primary_currency) },
      { name: "places", label: "Where it's kept", type: "custom", defaultValue: JSON.stringify([{ type: "cash", name: "", opening: "" }, { type: "bank", name: "", opening: "" }]),
        when: (v) => !single(v), render: (value, onChange) => <PlacesField value={value} onChange={onChange} providers={providerOptions(list)} /> },
      ...providerFields(list).map((f) => ({ ...f, when: (v: FormValues) => single(v) && (f.when ? f.when(v) : true) })),
      { name: "institution_name", label: "Bank, provider or app", type: "text", when: single, help: "Needed when the kind is Other." },
      { name: "masked_reference", label: "Last 4 digits", type: "text", maxLength: 8, help: "Never the full account number.", when: single },
      // Its currency follows the one chosen above, not the book's.
      { name: "opening_balance", label: "Opening balance", type: "custom", when: single, render: (value, onChange, v) => (
        <label className="ui-field">{`Opening balance (${text(v, "currency") || d.primary_currency})`}<MoneyInput value={value} onChange={onChange} /></label>) },
    ],
    onSubmit: async (v) => {
      const multi = !single(v);
      const drafts = multi ? readPlaces(String(v.places || "")) : [];
      const problem = multi ? placesProblem(drafts) : null;
      if (problem) throw new Error(problem);
      const provider_id = multi ? null : await providerToSend(v, d.id);
      await send(`${base}/accounts/`, "POST", {
        ...(provider_id ? { provider_id } : {}),
        name: text(v, "name"), account_type: text(v, "account_type"), currency: text(v, "currency").toUpperCase(), ...(d.personal ? {} : holdingBody(v)),
        ...(multi ? { places: drafts.map(placeBody) } : {
          institution_name: text(v, "institution_name"), masked_reference: text(v, "masked_reference"), opening_balance: text(v, "opening_balance") }),
      });
      refresh("Account added");
    },
  }); });

  const change = (a: FundAccount) => withPeople((rows) => void askForm({
    title: `Who has ${a.name}?`, submitLabel: "Save", fields: keeperFields(rows, a),
    intro: a.keeper ? `${keptWords(a)}. Everyone this changes will be told, and so will the approvers.` : undefined,
    onSubmit: async (v) => { await changeKeeper(a.id, v); refresh("Saved"); },
  }));

  const addPlace = (a: FundAccount) => void act(async () => {
    const list = await providersFor(d.id);
    void askForm({
    title: `Add a place to ${a.name}`, submitLabel: "Add place",
    fields: [
      { name: "account_type", label: "Kind", type: "select", required: true, defaultValue: "cash", options: PLACE_KINDS },
      { name: "name", label: "Name", type: "text", help: "Needed when the kind is Other." },
      ...providerFields(list),
      { name: "opening_balance", label: "Opening balance", type: "money", currency: a.currency, step: 0.01 },
    ],
    onSubmit: async (v) => {
      const provider_id = await providerToSend(v, d.id);
      await send(`/accounts/${a.id}/places/`, "POST", placeBody({ type: text(v, "account_type"), name: text(v, "name"), opening: text(v, "opening_balance"), provider_id: provider_id || undefined }));
      refresh("Place added");
    },
    });
  });

  /** Edit: its name and notes, and the bank or network it is kept with and what it charges. */
  const chargeSave = (a: FundAccount, list: ProviderList) => async (v: FormValues) => {
    if (chargesUnchanged(v, a, list)) return; // renaming never touches its charges, even when the list couldn't be read
    const body = await accountChargeBody(v, list, d.id);
    await send(`${base}/accounts/${a.id}/`, "PATCH", body);
  };
  const edit = (a: FundAccount) => void act(async () => {
    const list: ProviderList = await providersFor(d.id);
    void askEdit("account", a.id, { name: a.name }, act, { fields: [...providerFields(list, a.provider_id), ...accountRateFields(list, a)], save: chargeSave(a, list) });
  });
  /** A place inside a multi-account has no name to change here, only its bank or network and charges. */
  const bankOf = (a: FundAccount) => void act(async () => {
    const list: ProviderList = await providersFor(d.id);
    void askForm({ title: `Bank and charges: ${a.name}`, submitLabel: "Save", fields: [...providerFields(list, a.provider_id), ...accountRateFields(list, a)],
      onSubmit: async (v) => { await chargeSave(a, list)(v); refresh("Saved"); } });
  });

  const makeMulti = (a: FundAccount) => void askForm({
    title: `Keep ${a.name} in more than one place`, submitLabel: "Make it a multi-account",
    intro: "What's in it now becomes its first place, with its history unchanged.",
    fields: [{ name: "place_name", label: "Name for the first place", type: "text", defaultValue: a.institution_name || a.account_type_label || "" }],
    onSubmit: async (v) => { await send(`/accounts/${a.id}/make-multi/`, "POST", { place_name: text(v, "place_name") }); refresh("It's now a multi-account"); },
  });

  const history = (a: FundAccount) => void act(async () => {
    const rows = await send<Kept[]>(`/accounts/${a.id}/hand-over/`, "GET");
    void askForm({ title: `Who has kept ${a.name}`, submitLabel: "Close", onSubmit: async () => undefined,
      fields: [{ name: "rows", label: "Newest first", type: "custom", render: () => <KeptList rows={rows} shown={shown} /> }] });
  });

  const placeBook = isPlaceBook(d); // a business's or property's book: the console never keeps an account in it
  const mayAssign = d.access.manage && !d.personal && !placeBook;
  const row = (a: FundAccount, parent?: FundAccount) => (
    <tr key={a.id}>
      <td style={parent ? { paddingLeft: 24 } : undefined}>{a.name}{" "}
        <span className="muted">{[a.account_type === "multi" ? `${(a.places || []).length} ${(a.places || []).length === 1 ? "place" : "places"}` : kindOf(a),
          a.institution_name && a.institution_name !== a.name ? a.institution_name : null, a.masked_reference || null].filter(Boolean).join(" · ")}</span>
        {a.handover ? <span className="muted small block">{a.handover.immediate ? "Balance not confirmed yet" : `Being handed to ${a.handover.to}`}</span> : null}
      </td>
      <td className="muted">{parent || d.personal ? "" : keptWords(a)}{a.status !== "active" ? ` ${label(a.status)}` : ""}</td>
      <td style={{ textAlign: "right", whiteSpace: "nowrap" }}><strong aria-label={shown ? undefined : "Balance hidden"}>{hide(fmt(a.balance, a.currency))}</strong></td>
      <td>{parent ? (a.status === "active" && (mayAssign || a.may_move) ? (
        <ActionMenu label={`Actions for ${a.name}`} align="end" actions={[{ label: "Bank and charges", onSelect: () => bankOf(a) }]} />
      ) : null) : (
        <ActionMenu label={`Actions for ${a.name}`} align="end" actions={[
          { label: a.held_by ? "Change who records it" : a.keeper ? "Change keeper" : "Choose a keeper", hidden: !mayAssign || a.status === "closed", onSelect: () => change(a) },
          { label: "Add a place", hidden: a.account_type !== "multi" || !a.may_move || a.status !== "active", onSelect: () => addPlace(a) },
          { label: "Keep it in more than one place", hidden: !a.may_move || a.status !== "active" || !PLACE_KINDS.some((k) => k.value === a.account_type), onSelect: () => makeMulti(a) },
          { label: "Who has kept it", hidden: d.personal, onSelect: () => history(a) },
          { label: "Edit", hidden: !mayAssign && !a.may_move, onSelect: () => edit(a) },
          { label: "Delete", destructive: true, hidden: !d.access.manage || a.status === "closed", onSelect: () => void askChange("delete", "account", a.id, a.name, act) },
        ]} />
      )}</td>
    </tr>
  );

  return (
    <>
      <div className="section-head"><h3>Accounts</h3>
        {d.access.manage && !placeBook ? <Button type="button" variant="secondary" size="small" onClick={add}>Add an account</Button> : null}
      </div>
      {d.accounts.length === 0 ? <p className="empty-line">No accounts yet.</p> : (
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 14 }}>
          <tbody>{d.accounts.flatMap((a) => [row(a), ...(a.places || []).map((p) => row(p, a))])}</tbody>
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
