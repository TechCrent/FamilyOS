/**
 * Regular payments on the phone.
 *
 * - DueList: the dates money falls due. The keeper marks one paid or not paid (with why); an approver
 *   acknowledges it or raises a concern. The server says who may do what (`actions`).
 * - RegularPayments: a book's regular payments, for its page.
 */
import { useState } from "react";
import { View } from "react-native";
import { CalendarClock, Check, CircleAlert, CircleCheck, Pencil, Wallet, X } from "lucide-react-native";
import { ActionSheet, Chips, Empty, Meta, PrimaryButton, Row, Rows, SectionHead, Sheet, TextField, useToast, type SheetAction } from "./ui";
import { MoneyField } from "./MoneyField";
import { ReasonSheet } from "./forms";
import { DateField } from "./DateField";
import { LocalPages } from "./PagedList";
import { errorText } from "@/lib/api";
import { formatDate, toDateParam } from "@/lib/format";
import { isAmount, money, type Account, type Category } from "@/lib/finance";
import { ISO_DATE } from "@/lib/dates";
import { movable } from "@/lib/accounts";
import { useSession } from "@/lib/session";
import { marksProblem, withMarks } from "@/lib/marks";
import { MarksField, useMarks } from "./MarksPicker";
import { ChargeLine, useCharge } from "./ChargeLine";

export type PaymentDue = {
  id: string; plan_id: string; name: string; payee: string; currency: string; entity_id: string; fund: string; account_id: string;
  due_on: string; amount_due: string; amount_paid: string; outstanding: string;
  status: "expected" | "part_paid" | "paid" | "not_paid"; status_label: string; overdue: boolean; reason: string;
  marked_by: string | null; marked_at: string | null; waiting: boolean; acknowledged_by: string | null; concern: string;
  actions: { pay: boolean; not_paid: boolean; acknowledge: boolean };
};
export type RegularPlan = {
  id: string; name: string; payee: string; amount: string; currency: string; frequency: string; frequency_label: string;
  starts_on: string; ends_on: string | null; account_id: string; account: string; category_id: string; category: string; note: string;
  is_active: boolean; stopped_reason: string;
};
export type RegularBook = { plans: RegularPlan[]; dues: PaymentDue[]; marked: PaymentDue[]; may_manage: boolean };

const FREQUENCIES = [
  { id: "monthly", label: "Every month" }, { id: "weekly", label: "Every week" }, { id: "quarterly", label: "Every 3 months" },
  { id: "annual", label: "Every year" }, { id: "one_time", label: "Once" },
];
const TONE = { expected: "neutral", part_paid: "warning", paid: "success", not_paid: "danger" } as const;

export const canAct = (d: PaymentDue) => d.actions.pay || d.actions.not_paid || d.actions.acknowledge;

function dueMeta(d: PaymentDue, showFund?: boolean) {
  return [
    // The date first: it's what matters, and a long line is cut at the end.
    `${d.overdue ? "Was due" : "Due"} ${formatDate(d.due_on)}`,
    `to ${d.payee}`,
    showFund ? d.fund : null,
    d.status === "part_paid" ? `${money(d.outstanding, d.currency)} left` : null,
    d.marked_by ? `marked by ${d.marked_by}` : null,
    d.reason || null,
    d.concern ? `Concern: ${d.concern}` : d.acknowledged_by ? `acknowledged by ${d.acknowledged_by}` : d.waiting ? "waiting for an approver" : null,
  ].filter(Boolean).join(" · ");
}

export function DueList({ rows, onChanged, accounts, showFund, mask = (t: string) => t }: {
  rows: PaymentDue[]; onChanged: () => void; accounts?: Account[]; showFund?: boolean; mask?: (text: string) => string;
}) {
  const { call } = useSession();
  const toast = useToast();
  const [menu, setMenu] = useState<PaymentDue | null>(null);
  const [paying, setPaying] = useState<PaymentDue | null>(null);
  const [asking, setAsking] = useState<{ due: PaymentDue; action: "not_paid" | "concern" } | null>(null);

  async function post(due: PaymentDue, body: Record<string, unknown>, done: string) {
    await call(`/finance/payments-due/${due.id}/`, { method: "POST", body: JSON.stringify(body) });
    toast(done);
    onChanged();
  }
  const actionsFor = (d: PaymentDue): SheetAction[] => [
    ...(d.actions.acknowledge ? [{ label: "Acknowledge", icon: Check, onPress: () => void post(d, { action: "acknowledge" }, "Acknowledged").catch((e) => toast(errorText(e))) }] : []),
    ...(d.actions.pay ? [{ label: d.status === "part_paid" ? "Pay the rest" : "It's paid", icon: CircleCheck, onPress: () => setPaying(d) }] : []),
    ...(d.actions.not_paid ? [{ label: "Not paid", icon: X, onPress: () => setAsking({ due: d, action: "not_paid" as const }) }] : []),
    ...(d.actions.acknowledge ? [{ label: "Raise a concern", icon: CircleAlert, destructive: true, onPress: () => setAsking({ due: d, action: "concern" as const }) }] : []),
  ];
  return (
    <>
      <Rows>
        {rows.map((d) => (
          <Row key={d.id} icon={CalendarClock} title={d.name} meta={dueMeta(d, showFund)}
            aside={mask(money(d.status === "part_paid" ? d.outstanding : d.amount_due, d.currency))}
            status={d.status === "expected" && !d.overdue ? undefined : { label: d.overdue ? "Overdue" : d.status_label, tone: d.overdue ? "danger" : TONE[d.status] }}
            onPress={canAct(d) ? () => setMenu(d) : undefined} />
        ))}
      </Rows>
      <ActionSheet open={Boolean(menu)} title={menu ? `${menu.name}, ${money(menu.outstanding !== "0.00" ? menu.outstanding : menu.amount_due, menu.currency)}` : ""}
        actions={menu ? actionsFor(menu) : []} onClose={() => setMenu(null)} />
      {paying ? (
        <PaySheet due={paying} accounts={accounts} onClose={() => setPaying(null)}
          onSave={async (body) => { await post(paying, { action: "paid", ...body }, "Marked as paid"); setPaying(null); }} />
      ) : null}
      <ReasonSheet
        open={Boolean(asking)}
        title={asking?.action === "concern" ? "Raise a concern" : "Not paid"}
        intro={asking ? `${asking.due.name}, ${money(asking.due.amount_due, asking.due.currency)} to ${asking.due.payee}` : undefined}
        prompt={asking?.action === "concern" ? "What's the concern?" : "Why wasn't it paid?"}
        submitLabel={asking?.action === "concern" ? "Send" : "Save"}
        destructive={asking?.action === "concern"}
        onClose={() => setAsking(null)}
        onSubmit={async (reason) => {
          if (asking) await post(asking.due, { action: asking.action, reason }, asking.action === "concern" ? "They've been told" : "Marked as not paid");
        }}
      />
    </>
  );
}

function PaySheet({ due, accounts, onClose, onSave }: { due: PaymentDue; accounts?: Account[]; onClose: () => void; onSave: (body: Record<string, unknown>) => Promise<void> }) {
  const [amount, setAmount] = useState(due.outstanding);
  const [date, setDate] = useState(toDateParam(new Date()));
  const [account, setAccount] = useState(() => {
    const own = movable(accounts || []).filter((a) => a.currency === due.currency);
    return !own.length || own.some((a) => a.id === due.account_id) ? due.account_id : own[0].id;
  });
  const [reference, setReference] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const less = isAmount(amount) && Number(amount) < Number(due.outstanding);
  const from = movable(accounts || []).filter((a) => a.currency === due.currency);
  const charge = useCharge({ accountId: account, amount, currency: due.currency, itemKey: due.id });
  async function save() {
    if (!isAmount(amount)) return setError("Write the amount, e.g. 120 or 120.50.");
    if (!ISO_DATE.test(date)) return setError("Write the date as day/month/year.");
    if (less && !reason.trim()) return setError("Say why it isn't the full amount.");
    setBusy(true);
    setError(null);
    try {
      await onSave({ amount: amount.trim(), date, account_id: account, reference: reference.trim(), reason: less ? reason.trim() : "", ...(await charge.ready()) });
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  }
  return (
    <Sheet open title={`Pay ${due.payee}`} onClose={onClose}>
      <Meta style={{ marginBottom: 12 }}>{due.name}, due {formatDate(due.due_on)}. Saving records it as money out.</Meta>
      <MoneyField label={`Amount paid (${due.currency})`} value={amount} onChangeText={setAmount} error={error} />
      {less ? <TextField label="Why not the full amount" value={reason} onChangeText={setReason} /> : null}
      <DateField label="Date paid" value={date} onChange={setDate} max={toDateParam(new Date())} />
      {from.length > 1 ? (
        <>
          <Meta style={{ marginBottom: 2 }}>Paid from</Meta>
          <Chips label="Paid from" value={account} onChange={setAccount} options={from.map((a) => ({ id: a.id, label: a.name }))} />
          <View style={{ height: 12 }} />
        </>
      ) : null}
      <ChargeLine c={charge} />
      <TextField label="Reference (optional)" value={reference} onChangeText={setReference} />
      <PrimaryButton label="Mark as paid" busy={busy} onPress={() => void save()} />
    </Sheet>
  );
}

/** A book's regular payments: what's coming, what's set up, and what was marked. */
export function RegularPayments({ data, base, accounts, categories, defaultAccount, onChanged, mask }: {
  data: RegularBook; base: string; accounts: Account[]; categories: Category[]; defaultAccount: string; onChanged: () => void; mask: (text: string) => string;
}) {
  const { call } = useSession();
  const toast = useToast();
  const [form, setForm] = useState<RegularPlan | "new" | null>(null);
  const [menu, setMenu] = useState<RegularPlan | null>(null);
  const [stopping, setStopping] = useState<RegularPlan | null>(null);
  const manage = data.may_manage && accounts.length > 0;
  if (!manage && !data.plans.length) return null;
  return (
    <>
      <SectionHead title="Regular payments" action={manage ? { label: "Add", onPress: () => setForm("new") } : undefined} />
      {data.dues.length ? <LocalPages keepScroll rows={data.dues}>{(rows) => <DueList rows={rows} accounts={accounts} onChanged={onChanged} mask={mask} />}</LocalPages> : null}
      {data.plans.length ? (
        <>
          {data.dues.length ? <View style={{ height: 12 }} /> : null}
          <Rows>
            {data.plans.map((p) => (
              <Row key={p.id} icon={Wallet} title={p.name} aside={mask(money(p.amount, p.currency))} muted={!p.is_active}
                meta={[p.payee, p.frequency_label, `from ${p.account}`, p.ends_on ? `until ${formatDate(p.ends_on)}` : null, p.is_active ? null : `Stopped: ${p.stopped_reason}`].filter(Boolean).join(" · ")}
                onPress={manage && p.is_active ? () => setMenu(p) : undefined} />
            ))}
          </Rows>
        </>
      ) : <Empty icon={CalendarClock}>Wages, rent and other money you pay out regularly.</Empty>}
      {data.marked.length ? (
        <>
          <SectionHead title="Already marked" aside={data.marked.length} />
          <LocalPages keepScroll rows={data.marked}>{(rows) => <DueList rows={rows} accounts={accounts} onChanged={onChanged} mask={mask} />}</LocalPages>
        </>
      ) : null}
      <ActionSheet open={Boolean(menu)} title={menu?.name || ""} onClose={() => setMenu(null)} actions={menu ? [
        { label: "Change", icon: Pencil, onPress: () => setForm(menu) },
        { label: "Stop paying this", icon: X, destructive: true, onPress: () => setStopping(menu) },
      ] : []} />
      <ReasonSheet open={Boolean(stopping)} title={`Stop ${stopping?.name || ""}`} intro="Anything already due still has to be marked." prompt="Why is it stopping?" submitLabel="Stop it" destructive
        onClose={() => setStopping(null)}
        onSubmit={async (reason) => {
          if (!stopping) return;
          await call(`${base}/regular-payments/${stopping.id}/`, { method: "POST", body: JSON.stringify({ action: "stop", reason }) });
          toast("Stopped");
          onChanged();
        }} />
      {form ? <PlanForm base={base} plan={form === "new" ? null : form} accounts={accounts} categories={categories} defaultAccount={defaultAccount} onClose={() => setForm(null)}
        onSave={async (body) => {
          await call(form === "new" ? `${base}/regular-payments/` : `${base}/regular-payments/${form.id}/`, { method: "POST", body: JSON.stringify(body) });
          toast(form === "new" ? "Added" : "Changed");
          setForm(null);
          onChanged();
        }} /> : null}
    </>
  );
}

function PlanForm({ base, plan, accounts, categories, defaultAccount, onClose, onSave }: {
  base: string; plan: RegularPlan | null; accounts: Account[]; categories: Category[]; defaultAccount: string; onClose: () => void; onSave: (body: Record<string, unknown>) => Promise<void>;
}) {
  const spending = categories.filter((c) => c.kind === "expense");
  const [name, setName] = useState(plan?.name || "");
  const [payee, setPayee] = useState(plan?.payee || "");
  const [amount, setAmount] = useState(plan?.amount || "");
  const [frequency, setFrequency] = useState(plan?.frequency || "monthly");
  const [starts, setStarts] = useState(plan?.starts_on || toDateParam(new Date()));
  const [ends, setEnds] = useState(plan?.ends_on || "");
  const [account, setAccount] = useState(plan?.account_id || defaultAccount);
  const [category, setCategory] = useState(plan?.category_id || "");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const currency = accounts.find((a) => a.id === account)?.currency || plan?.currency || "";
  // Which place it is for: asked only for a new payment, and only when the server lists places.
  const marks = useMarks(plan ? null : base, true);
  const choices = plan ? accounts.filter((a) => a.currency === plan.currency) : accounts;
  async function save() {
    if (!name.trim()) return setError("Name the payment.");
    if (!payee.trim()) return setError("Say who is paid.");
    if (!isAmount(amount)) return setError("Write the amount, e.g. 120 or 120.50.");
    if (!plan && !ISO_DATE.test(starts)) return setError("Write the first date as day/month/year.");
    if (ends && !ISO_DATE.test(ends)) return setError("Write the last date as day/month/year.");
    if (!category) return setError("Choose a category.");
    if (plan && !reason.trim()) return setError("Say why it's changing.");
    const markProblem = plan ? null : marksProblem(marks.pick, amount);
    if (markProblem) return setError(markProblem);
    const body: Record<string, string | null> = { name: name.trim(), payee: payee.trim(), amount: amount.trim(), account_id: account, category_id: category, ends_on: ends || null };
    // Only what really changed is sent, so the record of the change says what it was.
    const before: Record<string, string | null> | null = plan && { name: plan.name, payee: plan.payee, amount: plan.amount, account_id: plan.account_id, category_id: plan.category_id, ends_on: plan.ends_on };
    const changed = before && Object.fromEntries(Object.entries(body).filter(([k, v]) => (k === "amount" ? Number(v) !== Number(before[k]) : v !== before[k])));
    if (changed && !Object.keys(changed).length) return setError("Nothing has changed.");
    setBusy(true);
    setError(null);
    try {
      await onSave(changed ? { ...changed, action: "change", reason: reason.trim() } : withMarks({ ...body, frequency, starts_on: starts }, marks.pick));
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  }
  return (
    <Sheet open title={plan ? "Change the payment" : "New regular payment"} onClose={onClose}>
      <TextField label="What it is" value={name} onChangeText={setName} placeholder="e.g. Gardener's wage" error={error} />
      <TextField label="Who is paid" value={payee} onChangeText={setPayee} />
      <MoneyField label={`Amount each time (${currency})`} value={amount} onChangeText={setAmount} />
      {plan ? null : (
        <>
          <Meta style={{ marginBottom: 2 }}>How often</Meta>
          <Chips label="How often" value={frequency} onChange={setFrequency} options={FREQUENCIES} />
          <View style={{ height: 12 }} />
          <DateField label={frequency === "one_time" ? "Date" : "First date"} value={starts} onChange={setStarts} />
        </>
      )}
      {(plan?.frequency || frequency) === "one_time" ? null : <DateField label="Last date (optional)" value={ends} onChange={setEnds} />}
      {choices.length > 1 ? (
        <>
          <Meta style={{ marginBottom: 2 }}>Paid from</Meta>
          <Chips label="Paid from" value={account} onChange={setAccount} options={choices.map((a) => ({ id: a.id, label: a.name }))} />
          <View style={{ height: 12 }} />
        </>
      ) : null}
      <Meta style={{ marginBottom: 2 }}>Category</Meta>
      <Chips label="Category" value={category} onChange={setCategory} options={spending.map((c) => ({ id: c.id, label: c.name }))} />
      <View style={{ height: 12 }} />
      {plan ? <TextField label="Why it's changing" value={reason} onChangeText={setReason} /> : <MarksField places={marks.places} pick={marks.pick} onChange={marks.setPick} total={amount} currency={currency} />}
      <PrimaryButton label="Save" busy={busy} onPress={() => void save()} />
    </Sheet>
  );
}
