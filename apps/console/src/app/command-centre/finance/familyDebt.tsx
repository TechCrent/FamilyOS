"use client";

/**
 * Family debt in the console: money the family has borrowed.
 * One page for every debt of the books the console may see: the total still owed per currency, each debt with how far
 * it is repaid, and the paid-off ones apart. The server decides who may do what (`actions`); this only asks and shows.
 */
import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { askConfirm, askForm } from "@/components/ui/ask";
import { chargeField, chargeToSend } from "./charges";
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { useAmountsShown } from "@/lib/amountsShown";
import { Button } from "@/components/ui/Button";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { LoadState } from "@/components/ui/LoadState";
import { Notice } from "@/components/ui/Notice";
import { Status } from "@/components/ui/Status";
import { RecordDocuments } from "@/components/RecordDocuments";
import { formatDate, formatDateTime } from "@/lib/format";
import { askChange, ChangesPanel } from "./changes";
import { apiFetch } from "@/lib/api";
import { ctx, fmt, send, today } from "./lib";

type Payment = { id: string; paid_on: string; amount: string; principal: string; interest: string; account: string; by: string | null; undone: boolean };
type Debt = {
  id: string; reference: string; lender: string; lender_person_id: string | null; fund: { id: string; name: string }; currency: string;
  purpose: string; status: string; settled: boolean; borrowed: string; repaid: string; left: string; forgiven: string; interest_due: string;
  rate: string; term_months: number | null; first_due_on: string | null; repay_by: string | null; instalment: string | null;
  next: { on: string; amount: string } | null; overdue: boolean; progress: string; opening: boolean; owed_since: string | null; reason: string;
  recorded_by: string | null; recorded_on: string; waiting: { id: string; what: string } | null;
  actions: { repay: boolean; edit: boolean; let_go: boolean; cancel: boolean; undo: boolean };
  payments?: Payment[]; history?: { at: string; text: string; by: string | null }[]; accounts?: { id: string; name: string }[];
};
type Fund = { id: string; name: string; currency: string; accounts: { id: string; name: string }[] };
type Overview = { totals: { currency: string; owed: string }[]; open: Debt[]; paid: Debt[]; funds: Fund[] };
type Change = {
  id: string; target_id: string; kind_label: string; target_label: string; name: string; reason: string; status_label: string; impact: string | null;
  rows: { label: string; before: string; after: string }[]; you: { approve: boolean; withdraw: boolean };
};
type Member = { person_id: string; display_name: string };

const table = { width: "100%", borderCollapse: "collapse" as const, fontSize: 14 };
const AMOUNT_IN_TEXT = /(?:[A-Z]{3} )?\d[\d,]*\.\d{2}(?![\d%])/g;
const isAmount = (v: string) => /^\d+(\.\d{1,2})?$/.test(v.replace(/,/g, "").trim()) && Number(v.replace(/,/g, "")) > 0;
const isRate = (v: string) => /^\d+(\.\d{1,4})?$/.test(v.trim()) && Number(v) <= 100;

function Bar({ percent, late }: { percent: number; late: boolean }) {
  const shown = Math.min(100, Math.max(0, percent));
  return (
    <div role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={shown} aria-label={`${shown} percent repaid`}
      style={{ height: 6, borderRadius: 3, background: "var(--line)", overflow: "hidden", minWidth: 120 }}>
      <div style={{ width: `${shown === 0 ? 0 : Math.max(2, shown)}%`, height: 6, background: late ? "var(--danger, #b3261e)" : "var(--accent, #8a6a1f)" }} />
    </div>
  );
}

/** The requests to let go, undo or cancel that are about one debt or its repayments, and no others. Amounts follow the eye. */
function DebtChanges({ ids, watch, mask, onChanged }: { ids: string[]; watch: unknown; mask: (v: string) => string; onChanged: () => void }) {
  const [rows, setRows] = useState<Change[]>([]);
  const [error, setError] = useState<string | null>(null);
  const key = ids.join(",");
  useEffect(() => {
    let current = true;
    send<Change[]>("/changes/?scope=open", "GET")
      .then((found) => { if (current) { setRows(found.filter((c) => key.split(",").includes(c.target_id))); setError(null); } })
      .catch(() => { if (current) setError("Requests about this debt couldn't be loaded. Try again."); });
    return () => { current = false; };
  }, [key, watch]);
  async function answer(c: Change, action: "withdraw" | "approve" | "reject") {
    const finish = async (reason: string) => {
      try {
        await send(`/changes/${c.id}/${action}/`, "POST", { reason });
        setError(null);
        onChanged();
      } catch (err) {
        setError(err instanceof Error ? err.message : "Could not do that.");
      }
    };
    if (action === "reject") {
      await askForm({ title: "Reject the request?", intro: mask(c.name), submitLabel: "Reject", destructive: true,
        fields: [{ name: "reason", label: "Why?", type: "textarea", required: true }], onSubmit: async (v) => { await send(`/changes/${c.id}/reject/`, "POST", { reason: text(v, "reason") }); onChanged(); } });
      return;
    }
    const title = action === "withdraw" ? "Withdraw the request?" : "Approve the request?";
    if (await askConfirm(mask(c.name), { title, confirmLabel: action === "withdraw" ? "Withdraw" : "Approve", destructive: action === "withdraw" })) await finish("");
  }
  if (!rows.length) return error ? <p className="muted" role="alert">{error}</p> : null;
  return (
    <section aria-label="Requests about this debt">
      <h4>Waiting for an answer</h4>
      {error ? <Notice tone="error">{error}</Notice> : null}
      {rows.map((c) => (
        <div key={c.id} style={{ padding: "8px 0", borderTop: "1px solid var(--line)" }}>
          <div><strong>{mask(`${c.kind_label} ${c.target_label.toLowerCase()}: ${c.name}`)}</strong></div>
          <div className="muted small">{c.status_label}</div>
          {c.impact ? <div className="muted small">{mask(c.impact)}</div> : null}
          {c.rows.map((x) => <div key={x.label} className="muted small">{mask(`${x.label}: ${x.before} to ${x.after}`)}</div>)}
          {c.reason ? <div className="muted small">{`Why: ${c.reason}`}</div> : null}
          <div className="cluster">
            {c.you.approve ? <Button type="button" size="small" onClick={() => void answer(c, "approve")}>Approve</Button> : null}
            {c.you.approve ? <Button type="button" size="small" variant="secondary" onClick={() => void answer(c, "reject")}>Reject</Button> : null}
            {c.you.withdraw ? <Button type="button" size="small" variant="secondary" onClick={() => void answer(c, "withdraw")}>Withdraw</Button> : null}
          </div>
        </div>
      ))}
    </section>
  );
}

function lenderFields(members: Member[], d?: Debt): FieldSpec[] {
  const person = Boolean(d?.lender_person_id) || !d;
  return [
    { name: "lender_kind", label: "Who lent it?", type: "select", required: true, defaultValue: person ? "person" : "name",
      options: [{ value: "person", label: "A family member" }, { value: "name", label: "Someone else" }] },
    { name: "lender_person_id", label: "Which family member?", type: "select", required: true, defaultValue: d?.lender_person_id || "", when: (v) => v.lender_kind === "person",
      options: members.map((m) => ({ value: m.person_id, label: m.display_name })) },
    { name: "lender_name", label: "Name of the lender", type: "text", required: true, defaultValue: d && !d.lender_person_id ? d.lender : "", when: (v) => v.lender_kind === "name" },
  ];
}

const lenderBody = (v: FormValues): Record<string, string> => (text(v, "lender_kind") === "person" ? { lender_person_id: text(v, "lender_person_id") } : { lender_name: text(v, "lender_name") });

export function FamilyDebtPage() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [open, setOpen] = useState<Debt | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  const [shown, setShown] = useAmountsShown();

  const load = useCallback(async () => {
    try {
      setData(await send<Overview>("/family-debt/", "GET"));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load family debt");
    }
  }, []);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);
  useEffect(() => {
    void apiFetch<Member[]>("/families/members/", ctx()).then(setMembers).catch(() => setMembers([]));
  }, []);

  async function show(id: string) {
    setOpen(await send<Debt>(`/family-debt/${id}/`, "GET"));
  }
  // A notice opens the debt it is about.
  const asked = useSearchParams().get("debt");
  useEffect(() => {
    if (!asked) return;
    void send<Debt>(`/family-debt/${encodeURIComponent(asked)}/`, "GET").then(setOpen)
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "Could not open that debt"));
  }, [asked]);
  /** Run something that changes the debt, then show the answer. */
  const act = async (fn: () => Promise<unknown>, done?: string, id?: string) => {
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
      return;
    }
    if (done) setNotice(done);
    await load();
    if (id) await show(id);
  };
  const after = async (done: string, id?: string) => { setNotice(done); await load(); if (id) await show(id); };
  /** The list, and the debt that is open beside it, as they are now. */
  const refresh = async () => { await load(); if (open) await show(open.id); };
  const hide = (v: string) => (shown ? v : v.split(" · ").map((p) => `${/[A-Z]{3}/.exec(p)?.[0] ?? ""} *****`.trim()).join(" · "));
  /** Hides each amount inside a sentence. */
  const maskText = (v: string) => (shown ? v : v.replace(AMOUNT_IN_TEXT, hide));

  function add() {
    const funds = data?.funds || [];
    const fundOf = (v: FormValues) => (funds.length === 1 ? funds[0].id : text(v, "fund_id"));
    void askForm({
      title: "Add a family debt", submitLabel: "Add the debt",
      intro: "Money the family has borrowed. It adds to what the fund owes, not to what it holds.",
      fields: [
        ...(funds.length > 1 ? [{ name: "fund_id", label: "Which fund borrowed it?", type: "select" as const, required: true, defaultValue: funds[0]?.id, options: funds.map((f) => ({ value: f.id, label: f.name })) }] : []),
        ...lenderFields(members),
        { name: "into", label: "Where did the money go?", type: "select", required: true, defaultValue: "account", options: [{ value: "account", label: "Into an account" }, { value: "existing", label: "A debt we already had" }] },
        ...funds.map((f): FieldSpec => ({ name: `account_${f.id}`, label: "Which account?", type: "select", required: true, defaultValue: f.accounts[0]?.id, options: f.accounts.map((a) => ({ value: a.id, label: a.name })),
          when: (v) => text(v, "into") === "account" && fundOf(v) === f.id,
          help: f.accounts.length ? undefined : "Nobody has an account here that you may put money into." })),
        { name: "amount", label: "How much was borrowed", type: "money", required: true, min: 0, step: 0.01, when: (v) => text(v, "into") === "account" },
        { name: "date", label: "When it came in", type: "date", required: true, defaultValue: today(), when: (v) => text(v, "into") === "account" },
        { name: "amount_existing", label: "How much is still owed", type: "money", required: true, min: 0, step: 0.01, when: (v) => text(v, "into") === "existing",
          help: "No money is put in any account, and it isn't counted as income." },
        { name: "owed_since", label: "Owed since", type: "date", required: true, defaultValue: today(), when: (v) => text(v, "into") === "existing" },
        { name: "rate", label: "Yearly interest (%)", type: "number", required: true, defaultValue: "0", min: 0, step: 0.01, help: "0 if there is none." },
        { name: "plan", label: "How will it be paid back?", type: "select", required: true, defaultValue: "none",
          options: [{ value: "instalments", label: "Monthly payments" }, { value: "date", label: "One date" }, { value: "none", label: "No date" }] },
        { name: "term_months", label: "How many months", type: "number", required: true, defaultValue: "12", min: 1, step: 1, when: (v) => text(v, "plan") === "instalments" },
        { name: "first_due_on", label: "First payment date", type: "date", required: true, defaultValue: today(), when: (v) => text(v, "plan") === "instalments" },
        { name: "repay_by", label: "Pay it back by", type: "date", required: true, defaultValue: today(), when: (v) => text(v, "plan") === "date" },
        { name: "purpose", label: "What was it for? (optional)", type: "text" },
      ],
      onSubmit: async (v) => {
        const existing = text(v, "into") === "existing";
        const amount = text(v, existing ? "amount_existing" : "amount");
        if (!isAmount(amount)) throw new Error("Write the amount, e.g. 1200 or 1200.50.");
        if (!isRate(text(v, "rate"))) throw new Error("Write the yearly interest as a number from 0 to 100.");
        const made = await send<Debt>("/family-debt/", "POST", {
          fund_id: fundOf(v), ...lenderBody(v), into: text(v, "into"), amount, rate: text(v, "rate"), plan: text(v, "plan"),
          term_months: text(v, "term_months") || undefined, first_due_on: text(v, "plan") === "instalments" ? text(v, "first_due_on") : undefined,
          repay_by: text(v, "plan") === "date" ? text(v, "repay_by") : undefined, purpose: text(v, "purpose"),
          account_id: existing ? undefined : text(v, `account_${fundOf(v)}`), date: existing ? undefined : text(v, "date"), owed_since: existing ? text(v, "owed_since") : undefined });
        await after("Debt added", made.id);
      },
    });
  }

  function repay(d: Debt) {
    const accounts = d.accounts || [];
    if (!accounts.length) { setError("Nobody has an account here that you may record money from. The account's keeper records it."); return; }
    void askForm({
      title: `Repay ${d.lender}`, submitLabel: "Record the repayment",
      intro: `${fmt(d.left, d.currency)} is left.${Number(d.interest_due) > 0 ? ` ${fmt(d.interest_due, d.currency)} of interest is due today and is taken first.` : ""} You can pay part of it.`,
      fields: [
        { name: "account", label: "Paid from", type: "select", required: true, defaultValue: accounts[0].id, options: accounts.map((a) => ({ value: a.id, label: a.name })) },
        { name: "amount", label: `How much (${d.currency})`, type: "money", required: true, min: 0, step: 0.01 },
        { name: "date", label: "When", type: "date", required: true, defaultValue: today(), max: today() },
        chargeField({ account: (v) => text(v, "account"), amount: (v) => text(v, "amount"), currency: d.currency }),
      ],
      onSubmit: async (v) => {
        await send(`/family-debt/${d.id}/repay/`, "POST", { account_id: text(v, "account"), amount: text(v, "amount"), date: text(v, "date"), ...chargeToSend(v, text(v, "account")) });
        await after("Repayment recorded", d.id);
      },
    });
  }

  function edit(d: Debt) {
    void askForm({
      title: "Correct this debt", submitLabel: "Save the change", intro: "Only the lender, purpose, interest and dates. What was borrowed and repaid stay as recorded.",
      fields: [
        ...lenderFields(members, d),
        { name: "purpose", label: "What was it for?", type: "text", defaultValue: d.purpose },
        ...(d.status === "active" ? [{ name: "rate", label: "Yearly interest (%)", type: "number" as const, required: true, defaultValue: d.rate, min: 0, step: 0.01, help: "A new rate counts from the date interest was last paid." }] : []),
        ...(d.status === "active" && d.term_months ? [{ name: "first_due_on", label: "First payment date", type: "date" as const, defaultValue: d.first_due_on || today() }] : []),
        ...(d.status === "active" && !d.term_months ? [{ name: "repay_by", label: "Pay it back by", type: "date" as const, defaultValue: d.repay_by || "" }] : []),
        { name: "reason", label: "Why are you changing it?", type: "textarea", required: true },
      ],
      onSubmit: async (v) => {
        const body: Record<string, string> = { reason: text(v, "reason"), ...lenderBody(v), purpose: text(v, "purpose") };
        if (d.status === "active") body.rate = text(v, "rate");
        if (d.status === "active" && d.term_months) body.first_due_on = text(v, "first_due_on");
        if (d.status === "active" && !d.term_months) body.repay_by = text(v, "repay_by");
        await send(`/family-debt/${d.id}/edit/`, "POST", body);
        await after("Changed", d.id);
      },
    });
  }

  const ask = (d: Debt, target: "debt" | "debt_repayment", id: string, action: string, title: string, name: string) =>
    askChange("correct", target, id, name, act, { action, title }).then(refresh);

  function actions(d: Debt): MenuAction[] {
    const latest = (d.payments || []).find((p) => !p.undone);
    return [
      { label: "Open details", onSelect: () => void show(d.id) },
      { label: "Record a repayment", hidden: !d.actions.repay, onSelect: () => void send<Debt>(`/family-debt/${d.id}/`, "GET").then(repay) },
      { label: "Correct a mistake", hidden: !d.actions.edit, onSelect: () => edit(d) },
      { label: "The lender let the rest go", destructive: true, hidden: !d.actions.let_go,
        onSelect: () => void ask(d, "debt", d.id, "let_go", `Let go of what is left of the debt to ${d.lender}?`, `debt to ${d.lender}`) },
      { label: "Undo the latest repayment", destructive: true, hidden: !d.actions.undo || !latest,
        onSelect: () => latest && void ask(d, "debt_repayment", latest.id, "undo", "Undo the latest repayment?", `repayment of ${fmt(latest.amount, d.currency)}`) },
      { label: "Cancel this debt", destructive: true, hidden: !d.actions.cancel,
        onSelect: () => void ask(d, "debt", d.id, "cancel", `Cancel the debt to ${d.lender}?`, `debt to ${d.lender}`) },
    ];
  }

  function rows(list: Debt[]) {
    return (
      <table style={table}>
        <tbody>
          {list.map((d) => (
            <tr key={d.id} style={{ borderTop: "1px solid var(--line)" }}>
              <td style={{ padding: "8px 0" }}>
                <strong>{d.lender}</strong> <span className="muted small">{d.reference}</span>
                <span className="block muted">{d.fund.name}{d.purpose ? ` · ${d.purpose}` : ""}</span>
                <span className="block muted small">
                  {hide(fmt(d.repaid, d.currency))} repaid of {hide(fmt(d.borrowed, d.currency))}
                  {d.next ? ` · ${d.overdue ? "was due" : "next"} ${hide(fmt(d.next.amount, d.currency))} on ${formatDate(d.next.on)}` : d.settled ? "" : " · no date set"}
                </span>
                {!d.settled ? <Bar percent={Number(d.progress)} late={d.overdue} /> : null}
              </td>
              <td className="num" style={{ whiteSpace: "nowrap", textAlign: "right" }}>{d.settled ? "Paid off" : hide(fmt(d.left, d.currency))}</td>
              <td>
                <Status tone={d.settled ? "success" : d.overdue ? "danger" : d.waiting ? "warning" : "neutral"}>
                  {d.settled ? (Number(d.forgiven) > 0 ? "Let go" : "Paid off") : d.overdue ? "Overdue" : d.waiting ? `${d.waiting.what} asked` : "Owing"}
                </Status>
              </td>
              <td style={{ whiteSpace: "nowrap" }}>
                <ActionMenu label={`Actions for ${d.lender}`} align="end" actions={actions(open?.id === d.id ? open : d)} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  }

  return (
    <div className="finance-debt">
      <div className="section-head">
        <h2>Family debt</h2>
        <div className="cluster">
          <Button type="button" variant="quiet" size="small" onClick={() => setShown((v) => !v)} aria-pressed={shown}>{shown ? "Hide amounts" : "Show amounts"}</Button>
          {data?.funds.length ? <Button type="button" size="small" onClick={add}>Add a debt</Button> : null}
        </div>
      </div>
      <p className="muted">Money the family has borrowed. Funds, investments and what is owed are never added together.</p>
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}
      {!data && !error ? <LoadState label="Loading family debt" /> : null}
      {data ? (
        <>
          <div className="figures four">
            <div className="figure">
              <p className="figure-label">Still owed</p>
              <p className="figure-value num">{data.totals.length ? hide(data.totals.map((t) => fmt(t.owed, t.currency)).join(" · ")) : "Nothing"}</p>
              <p className="muted">With interest due today.</p>
            </div>
          </div>
          <div className="section-head"><h3>Still owed</h3></div>
          {data.open.length ? rows(data.open) : <p className="muted">The family owes nothing in the books you can see.</p>}
          {data.paid.length ? <><div className="section-head"><h3>Paid off</h3></div>{rows(data.paid)}</> : null}
          {open ? (
            <section aria-label={`${open.lender} in detail`} style={{ marginTop: 16 }}>
              <div className="section-head">
                <h3>{open.lender}</h3>
                <Button type="button" variant="quiet" size="small" onClick={() => setOpen(null)}>Close</Button>
              </div>
              {!open.settled ? <Bar percent={Number(open.progress)} late={open.overdue} /> : null}
              <p className={open.overdue ? "ui-error" : "muted"}>
                {open.settled
                  ? (Number(open.forgiven) > 0 ? `${hide(fmt(open.forgiven, open.currency))} was let go${open.reason ? `: ${open.reason}` : ""}` : "Nothing is left to pay.")
                  : open.overdue ? "A payment is overdue." : open.next ? `Next payment ${hide(fmt(open.next.amount, open.currency))} on ${formatDate(open.next.on)}` : "No pay-back date set."}
                {open.overdue && open.next ? ` It was ${hide(fmt(open.next.amount, open.currency))}, due ${formatDate(open.next.on)}.` : ""}
              </p>
              {open.purpose ? <p className="muted">For: {open.purpose}</p> : null}
              {open.waiting ? <p className="muted">A request to {open.waiting.what.toLowerCase()} this is waiting for an answer.</p> : null}
              <DebtChanges ids={[open.id, ...(open.payments || []).map((p) => p.id)]} watch={open} mask={maskText} onChanged={() => void refresh()} />
              <div className="figures four">
                <div className="figure"><p className="figure-label">Borrowed</p><p className="figure-value num">{hide(fmt(open.borrowed, open.currency))}</p></div>
                <div className="figure"><p className="figure-label">Repaid</p><p className="figure-value num">{hide(fmt(open.repaid, open.currency))}</p></div>
                <div className="figure"><p className="figure-label">Left</p><p className="figure-value num">{hide(fmt(open.left, open.currency))}</p>
                  <p className="muted">{Number(open.interest_due) > 0 ? `${hide(fmt(open.interest_due, open.currency))} interest due today` : "No interest due"}</p></div>
              </div>
              <p className="muted small">
                {Number(open.rate) > 0 ? `${open.rate}% a year` : "No interest"} · {open.term_months ? `${open.term_months} months, ${hide(fmt(open.instalment, open.currency))} each` : open.repay_by ? `pay back by ${formatDate(open.repay_by)}` : "no pay-back date"}
                {open.opening ? ` · a debt the family already had, from ${formatDate(open.owed_since)}` : ` · since ${formatDate(open.owed_since || open.recorded_on)}`}
                {open.recorded_by ? ` by ${open.recorded_by}` : ""}
              </p>
              <h4>Repayments</h4>
              {open.payments?.length ? (
                <table style={table}><tbody>{open.payments.map((p) => (
                  <tr key={p.id} style={{ borderTop: "1px solid var(--line)" }}>
                    <td>{formatDate(p.paid_on)}{p.undone ? " (undone)" : ""}</td><td className="num">{hide(fmt(p.amount, open.currency))}</td>
                    <td className="muted small">{`From ${p.account}${Number(p.interest) > 0 ? ` · ${hide(fmt(p.interest, open.currency))} was interest` : ""}${p.by ? ` · ${p.by}` : ""}`}</td>
                  </tr>))}</tbody></table>
              ) : <p className="muted">Nothing has been repaid yet.</p>}
              <h4>History</h4>
              {open.history?.length ? <ul className="plain">{open.history.map((h, i) => <li key={i} className="muted small">{`${formatDateTime(h.at)}${h.by ? `, ${h.by}` : ""}: ${h.text.replace(AMOUNT_IN_TEXT, hide)}`}</li>)}</ul> : <p className="muted">Nothing recorded yet.</p>}
              <RecordDocuments recordType="Loan" recordId={open.id} />
            </section>
          ) : null}
          {open ? null : <ChangesPanel onChanged={() => void refresh()} />}
        </>
      ) : null}
    </div>
  );
}
