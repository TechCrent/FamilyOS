"use client";

/** Regular payments: expected money out. The account's keeper marks each date; an approver takes note. */
import React, { useCallback, useEffect, useState } from "react";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { Pager, useLocalPages } from "@/components/ui/Pager";
import { Part, Split } from "@/components/ui/Split";
import { Status } from "@/components/ui/Status";
import { formatDate } from "@/lib/format";
import { chargeField, chargeToSend } from "./charges";
import { type Act, fmt, send, today } from "./lib";

type Due = {
  id: string; name: string; payee: string; currency: string; account_id: string; due_on: string; amount_due: string; amount_paid: string;
  outstanding: string; status: "expected" | "part_paid" | "paid" | "not_paid"; status_label: string; overdue: boolean; reason: string;
  marked_by: string | null; waiting: boolean; acknowledged_by: string | null; concern: string;
  actions: { pay: boolean; not_paid: boolean; acknowledge: boolean };
};
type Plan = {
  id: string; name: string; payee: string; amount: string; currency: string; frequency: string; frequency_label: string; starts_on: string;
  ends_on: string | null; account_id: string; account: string; category_id: string; category: string; is_active: boolean; stopped_reason: string;
};
type Book = { plans: Plan[]; dues: Due[]; marked: Due[]; may_manage: boolean };
type Detail = {
  primary_currency: string; default_account_id?: string | null;
  accounts: { id: string; name: string; currency: string }[];
  categories: { id: string; name: string; kind: string }[];
};

const FREQUENCIES = [["monthly", "Every month"], ["weekly", "Every week"], ["quarterly", "Every three months"], ["annual", "Every year"], ["one_time", "Once"]]
  .map(([value, label]) => ({ value, label }));
const TONE = { expected: "neutral", part_paid: "warning", paid: "success", not_paid: "danger" } as const;

export function RegularPayments({ d, act, base }: { d: Detail; act: Act; base: string }) {
  const [data, setData] = useState<Book>({ plans: [], dues: [], marked: [], may_manage: false });
  const load = useCallback(async () => {
    setData(await send<Book>(`${base}/regular-payments/`, "GET"));
  }, [base]);
  useEffect(() => {
    void Promise.resolve().then(load).catch(() => undefined);
  }, [load]);

  function ask(title: string, submitLabel: string, fields: FieldSpec[], path: string, body: (v: FormValues) => Record<string, unknown>, done: string,
    opts?: { intro?: string; destructive?: boolean }) {
    void askForm({
      title, submitLabel, fields, ...opts,
      onSubmit: async (v) => {
        await send(path, "POST", body(v));
        void act(async () => undefined, done).then(load);
      },
    });
  }
  const why = (label: string): FieldSpec[] => [{ name: "reason", label, type: "textarea", required: true }];
  const accounts = (currency?: string) => d.accounts.filter((a) => !currency || a.currency === currency).map((a) => ({ value: a.id, label: `${a.name} (${a.currency})` }));

  function pay(x: Due) {
    ask(`Pay ${x.payee}`, "Mark as paid", [
      { name: "amount", label: "Amount paid", type: "money", currency: x.currency, required: true, min: 0, step: 0.01, defaultValue: x.outstanding },
      { name: "date", label: "Date paid", type: "date", required: true, defaultValue: today() },
      { name: "account_id", label: "Paid from", type: "select", required: true, defaultValue: x.account_id, options: accounts(x.currency) },
      { name: "reference", label: "Reference", type: "text" },
      { name: "reason", label: "If it isn't the full amount, why", type: "text" },
      chargeField({ account: (v) => text(v, "account_id"), amount: (v) => text(v, "amount"), currency: x.currency }),
    ], `/payments-due/${x.id}/`, (v) => ({ action: "paid", amount: text(v, "amount"), date: text(v, "date"), account_id: text(v, "account_id"), reference: text(v, "reference"), reason: text(v, "reason"),
      ...chargeToSend(v, text(v, "account_id")) }),
    `${x.name} marked as paid`, { intro: `${x.name}, due ${formatDate(x.due_on)}. Saving records it as money out.` });
  }
  const notPaid = (x: Due) => ask(`${x.name} not paid`, "Save", why("Why wasn't it paid?"), `/payments-due/${x.id}/`, (v) => ({ action: "not_paid", reason: text(v, "reason") }), `${x.name} marked as not paid`);
  const concern = (x: Due) => ask(`Raise a concern about ${x.name}`, "Send", why("What's the concern?"), `/payments-due/${x.id}/`, (v) => ({ action: "concern", reason: text(v, "reason") }), "They've been told", { destructive: true });
  const acknowledge = (x: Due) => void act(() => send(`/payments-due/${x.id}/`, "POST", { action: "acknowledge" }), "Acknowledged").then(load);

  function fields(p?: Plan): FieldSpec[] {
    return [
      { name: "name", label: "What it is", type: "text", required: true, placeholder: "For example, gardener's wage", defaultValue: p?.name },
      { name: "payee", label: "Who is paid", type: "text", required: true, defaultValue: p?.payee },
      { name: "amount", label: "Amount each time", type: "money", currency: p?.currency ?? d.primary_currency, required: true, min: 0, step: 0.01, defaultValue: p?.amount },
      ...(p ? [] : [
        { name: "frequency", label: "How often", type: "select", required: true, defaultValue: "monthly", options: FREQUENCIES },
        { name: "starts_on", label: "First date", type: "date", required: true, defaultValue: today() },
      ] as FieldSpec[]),
      { name: "ends_on", label: "Last date", type: "date", defaultValue: p?.ends_on ?? undefined },
      { name: "account_id", label: "Paid from", type: "select", required: true, defaultValue: p?.account_id ?? d.default_account_id ?? d.accounts[0]?.id, options: accounts(p?.currency) },
      { name: "category_id", label: "Category", type: "select", required: true, defaultValue: p?.category_id, options: d.categories.filter((c) => c.kind === "expense").map((c) => ({ value: c.id, label: c.name })) },
      ...(p ? why("Why it's changing") : []),
    ];
  }
  const add = () => ask("New regular payment", "Add", fields(), `${base}/regular-payments/`, (v) => ({
    name: text(v, "name"), payee: text(v, "payee"), amount: text(v, "amount"), frequency: text(v, "frequency"), starts_on: text(v, "starts_on"),
    ends_on: text(v, "ends_on") || null, account_id: text(v, "account_id"), category_id: text(v, "category_id"),
  }), "Regular payment added");
  function change(p: Plan) {
    ask(`Change ${p.name}`, "Save", fields(p), `${base}/regular-payments/${p.id}/`, (v) => {
      // Only what really changed is sent, so the record of the change says what it was.
      const now: Record<string, string | null> = { name: text(v, "name"), payee: text(v, "payee"), amount: text(v, "amount"), ends_on: text(v, "ends_on") || null, account_id: text(v, "account_id"), category_id: text(v, "category_id") };
      const before: Record<string, string | null> = { name: p.name, payee: p.payee, amount: p.amount, ends_on: p.ends_on, account_id: p.account_id, category_id: p.category_id };
      const changed = Object.entries(now).filter(([k, x]) => (k === "amount" ? Number(x) !== Number(before[k]) : x !== before[k]));
      return { ...Object.fromEntries(changed), action: "change", reason: text(v, "reason") };
    }, `${p.name} changed`);
  }
  const stop = (p: Plan) => ask(`Stop ${p.name}`, "Stop it", why("Why is it stopping?"), `${base}/regular-payments/${p.id}/`, (v) => ({ action: "stop", reason: text(v, "reason") }),
    `${p.name} stopped`, { intro: "Anything already due still has to be marked.", destructive: true });

  return (
    <Split label="Regular payments" kind="pill" param="part">
      <Part label="To pay" count={data.dues.length}>
        <h3>To pay</h3>
        {data.dues.length ? <Dues rows={data.dues} {...{ pay, notPaid, acknowledge, concern }} /> : <p className="empty-line">Nothing is due in the next month.</p>}
      </Part>
      <Part label="Marked" count={data.marked.filter((x) => x.waiting).length}>
        <h3>Marked</h3>
        {data.marked.length ? <Dues rows={data.marked} {...{ pay, notPaid, acknowledge, concern }} /> : <p className="empty-line">Nothing has been marked yet.</p>}
      </Part>
      <Part label="Set up">
        <div className="section-head"><h3>Regular payments</h3>
          {data.may_manage && d.accounts.length ? <Button type="button" variant="secondary" size="small" onClick={add}>New regular payment</Button> : null}
        </div>
        {data.plans.length ? (
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 14 }}><tbody>
            {data.plans.map((p) => (
              <tr key={p.id} style={{ borderTop: "1px solid var(--line)" }}>
                <td><strong>{p.name}</strong><span className="muted small block">{[p.payee, `from ${p.account}`, p.category, `since ${formatDate(p.starts_on)}`, p.ends_on ? `until ${formatDate(p.ends_on)}` : null, p.is_active ? null : `Stopped: ${p.stopped_reason}`].filter(Boolean).join(" · ")}</span></td>
                <td>{p.frequency_label}</td>
                <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>{fmt(p.amount, p.currency)}</td>
                <td>{data.may_manage && p.is_active ? <ActionMenu label={`Actions for ${p.name}`} align="end" actions={[
                  { label: "Change", onSelect: () => change(p) }, { label: "Stop", destructive: true, onSelect: () => stop(p) },
                ]} /> : null}</td>
              </tr>
            ))}
          </tbody></table>
        ) : <p className="empty-line">No regular payments yet.</p>}
      </Part>
    </Split>
  );
}

type DueActions = { pay: (x: Due) => void; notPaid: (x: Due) => void; acknowledge: (x: Due) => void; concern: (x: Due) => void };

function Dues({ rows, pay, notPaid, acknowledge, concern }: { rows: Due[] } & DueActions) {
  const pages = useLocalPages(rows);
  return (
    <>
      <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 14 }}>
        <thead><tr><th style={{ textAlign: "left" }}>Payment</th><th style={{ textAlign: "left" }}>Due</th><th style={{ textAlign: "right" }}>Amount</th><th style={{ textAlign: "left" }}>Status</th><th /></tr></thead>
        <tbody>
          {pages.results.map((x) => (
            <tr key={x.id} style={{ borderTop: "1px solid var(--line)" }}>
              <td>{x.name}<span className="muted small block">{[x.payee, x.marked_by ? `marked by ${x.marked_by}` : null, x.reason].filter(Boolean).join(" · ")}</span></td>
              <td style={{ whiteSpace: "nowrap" }}>{formatDate(x.due_on)}</td>
              <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>{fmt(x.amount_due, x.currency)}{x.status === "part_paid" ? <span className="muted small block">{fmt(x.outstanding, x.currency)} left</span> : null}</td>
              <td><Status tone={x.overdue ? "danger" : TONE[x.status]}>{x.overdue ? "Overdue" : x.status_label}</Status>
                <span className="muted small block">{x.concern ? `Concern: ${x.concern}` : x.acknowledged_by ? `Acknowledged by ${x.acknowledged_by}` : x.waiting ? "Waiting for an approver" : ""}</span></td>
              <td style={{ whiteSpace: "nowrap" }}>
                {x.actions.pay || x.actions.not_paid || x.actions.acknowledge ? <ActionMenu label={`Actions for ${x.name}, due ${formatDate(x.due_on)}`} align="end" actions={[
                  { label: "Acknowledge", hidden: !x.actions.acknowledge, onSelect: () => acknowledge(x) },
                  { label: x.status === "part_paid" ? "Pay the rest" : "Mark as paid", hidden: !x.actions.pay, onSelect: () => pay(x) },
                  { label: "Not paid", hidden: !x.actions.not_paid, onSelect: () => notPaid(x) },
                  { label: "Raise a concern", destructive: true, hidden: !x.actions.acknowledge, onSelect: () => concern(x) },
                ]} /> : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <Pager page={pages} onChange={pages.setPage} />
    </>
  );
}
