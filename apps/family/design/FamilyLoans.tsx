/**
 * Family loans on the phone.
 *
 * - MyLoans: your loans from family funds; "I've paid back…" tells the keeper, and it counts
 *   only once they confirm it.
 * - FundLoans: who owes a fund. The keeper records or confirms repayments; an approver can
 *   forgive (write off) a loan. The server says who may do what (`actions`).
 */
import { useEffect, useState } from "react";
import { DocumentsSheet } from "./DocumentsSheet";
import { View } from "react-native";
import { Landmark } from "lucide-react-native";
import { ActionSheet, Chips, Meta, PrimaryButton, Row, Rows, Sheet, TextField, useToast, type SheetAction } from "./ui";
import { MoneyField } from "./MoneyField";
import { ReasonSheet } from "./forms";
import { errorText } from "@/lib/api";
import { formatDate, labelFor, statusTone, toDateParam } from "@/lib/format";
import { isAmount, money, type Account } from "@/lib/finance";
import { movable, places } from "@/lib/accounts";
import { useSession } from "@/lib/session";
import { DateField } from "./DateField";
import { ISO_DATE } from "@/lib/dates";

export type Report = { id: string; amount: string; paid_on: string; note: string; status: string; status_label: string; decided_by: string | null; reason: string };
export type LoanRow = {
  id: string;
  reference: string;
  counterparty: string;
  lender?: string;
  principal: string;
  outstanding: string;
  currency: string;
  status: string;
  repay_by: string | null;
  overdue?: boolean;
  purpose: string;
  reports: Report[];
  actions: { repay: boolean; write_off: boolean; report: boolean } | null;
  schedule?: { arrears: string; instalment: string };
};

function loanMeta(l: LoanRow, mine: boolean) {
  const waiting = l.reports.filter((r) => r.status === "reported");
  const overdue = l.overdue ?? Number(l.schedule?.arrears || 0) > 0;
  return [
    mine ? l.lender : null,
    l.purpose || null,
    `of ${money(l.principal, l.currency)}`,
    l.repay_by ? `${overdue ? "was due" : "pay back by"} ${formatDate(l.repay_by)}` : null,
    waiting.length ? `${money(String(waiting.reduce((n, r) => n + Number(r.amount), 0)), l.currency)} waiting for the keeper` : null,
  ].filter(Boolean).join(" · ");
}

/** Your own loans: what's left, and "I've paid back…". */
export function MyLoans({ loans, onChanged, mask = (t: string) => t }: { loans: LoanRow[]; onChanged: () => void; mask?: (text: string) => string }) {
  const [paying, setPaying] = useState<LoanRow | null>(null);
  const [menu, setMenu] = useState<LoanRow | null>(null);
  const [docsOf, setDocsOf] = useState<LoanRow | null>(null);
  return (
    <>
      <Rows>
        {loans.map((l) => {
          const overdue = Number(l.schedule?.arrears || 0) > 0;
          return (
            <Row
              key={l.id}
              icon={Landmark}
              title={l.lender || l.counterparty}
              meta={loanMeta(l, false)}
              metaDanger={overdue}
              aside={mask(money(l.outstanding, l.currency))}
              status={{ label: overdue ? "Overdue" : labelFor(l.status), tone: overdue ? "danger" : statusTone(l.status) }}
              onPress={() => setMenu(l)}
              accessibilityLabel={`${l.lender || l.counterparty}, ${mask(money(l.outstanding, l.currency))} left. Tap for more.`}
            />
          );
        })}
      </Rows>
      <ActionSheet
        open={Boolean(menu)}
        title={menu ? `${menu.lender || menu.counterparty}${menu.status === "active" ? `: ${mask(money(menu.outstanding, menu.currency))} left` : ""}` : ""}
        onClose={() => setMenu(null)}
        actions={menu ? [
          ...(menu.actions?.report ? [{ label: "I've paid some back", onPress: () => setPaying(menu) }] : []),
          { label: "Documents", hint: "The agreement and repayment proof", onPress: () => setDocsOf(menu) },
        ] : []}
      />
      <PaidBackSheet loan={paying} onClose={() => setPaying(null)} onDone={onChanged} />
      <DocumentsSheet record={docsOf ? { type: "Loan", id: docsOf.id, title: docsOf.lender || docsOf.counterparty } : null} onClose={() => setDocsOf(null)} />
    </>
  );
}

function PaidBackSheet({ loan, onClose, onDone }: { loan: LoanRow | null; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(toDateParam(new Date()));
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Each loan starts clean: nothing is kept from the last one opened.
  useEffect(() => {
    setAmount("");
    setDate(toDateParam(new Date()));
    setNote("");
    setError(null);
  }, [loan?.id]);
  if (!loan) return null;
  return (
    <Sheet open title="I've paid back" onClose={onClose}>
      <Meta style={{ marginBottom: 12 }}>
        {money(loan.outstanding, loan.currency)} is left. The keeper confirms it once the money is in; until then it doesn&apos;t count.
      </Meta>
      <MoneyField label={`How much (${loan.currency})`} value={amount} onChangeText={setAmount} placeholder="0.00" error={error} />
      <DateField label="When" value={date} onChange={setDate} max={toDateParam(new Date())} />
      <TextField label="How you paid (optional)" value={note} onChangeText={setNote} placeholder="e.g. Bank transfer to Kwame" />
      <PrimaryButton
        label="Tell the keeper"
        busy={busy}
        onPress={async () => {
          if (!isAmount(amount)) return setError("Write the amount, e.g. 120 or 120.50.");
          if (!ISO_DATE.test(date)) return setError("Write the date as day/month/year.");
          setBusy(true);
          setError(null);
          try {
            await call(`/finance/loans/${loan.id}/repaid/`, { method: "POST", body: JSON.stringify({ amount: amount.trim(), date: date.trim(), note: note.trim() }) });
            toast("Sent to the keeper");
            setAmount("");
            setNote("");
            onClose();
            onDone();
          } catch (e) {
            setError(errorText(e));
          } finally {
            setBusy(false);
          }
        }}
      />
    </Sheet>
  );
}

/** Who owes a fund, and the keeper's and approvers' actions on it. */
export function FundLoans({ loans, base, accounts, onChanged, mask = (t: string) => t }: { loans: LoanRow[]; base: string; accounts: Account[]; onChanged: () => void; mask?: (text: string) => string }) {
  const { call } = useSession();
  const toast = useToast();
  const [menu, setMenu] = useState<LoanRow | null>(null);
  const [repaying, setRepaying] = useState<{ loan: LoanRow; report?: Report } | null>(null);
  const [declining, setDeclining] = useState<Report | null>(null);
  const [forgiving, setForgiving] = useState<LoanRow | null>(null);
  const [docsOf, setDocsOf] = useState<LoanRow | null>(null);

  function actionsFor(l: LoanRow): SheetAction[] {
    const out: SheetAction[] = [];
    if (l.actions?.repay) {
      const reported = l.reports.filter((x) => x.status === "reported");
      reported.forEach((r, i) => {
        // Two reports of the same amount on the same day are numbered, so each can be told apart.
        const twin = reported.filter((x) => x.amount === r.amount && x.paid_on === r.paid_on);
        const nth = twin.length > 1 ? ` (report ${twin.indexOf(r) + 1} of ${twin.length})` : "";
        const what = `${money(r.amount, l.currency)} paid ${formatDate(r.paid_on)}${nth}`;
        out.push({ key: `confirm-${r.id}`, label: `Confirm ${what}`, hint: r.note || "Reported by the borrower", onPress: () => setRepaying({ loan: l, report: r }) });
        out.push({ key: `decline-${r.id}-${i}`, label: `It didn't come in: ${what}`, destructive: true, hint: r.note || undefined, onPress: () => setDeclining(r) });
      });
      out.push({ label: "Record a repayment", onPress: () => setRepaying({ loan: l }) });
    }
    if (l.actions?.write_off) out.push({ label: "Forgive or write off", destructive: true, hint: "What's left won't be paid back", onPress: () => setForgiving(l) });
    out.push({ label: "Documents", hint: "The agreement and repayment proof", onPress: () => setDocsOf(l) });
    return out;
  }

  return (
    <>
      <Rows>
        {loans.map((l) => {
          const can = true; // every loan has its Documents
          return (
            <Row
              key={l.id}
              icon={Landmark}
              title={l.counterparty}
              meta={loanMeta(l, false)}
              metaDanger={Boolean(l.overdue)}
              aside={l.status === "active" ? mask(money(l.outstanding, l.currency)) : undefined}
              status={{ label: l.overdue ? "Overdue" : labelFor(l.status), tone: l.overdue ? "danger" : statusTone(l.status) }}
              onPress={can ? () => setMenu(l) : undefined}
            />
          );
        })}
      </Rows>
      <ActionSheet open={Boolean(menu)} title={menu ? `${menu.counterparty}${menu.status === "active" ? `: ${mask(money(menu.outstanding, menu.currency))} left` : ""}` : ""} actions={menu ? actionsFor(menu) : []} onClose={() => setMenu(null)} />
      <DocumentsSheet record={docsOf ? { type: "Loan", id: docsOf.id, title: docsOf.counterparty } : null} onClose={() => setDocsOf(null)} />
      <RepaySheet value={repaying} base={base} accounts={accounts} onClose={() => setRepaying(null)} onDone={onChanged} />
      <ReasonSheet
        open={Boolean(declining)}
        title="It didn't come in"
        prompt="Why isn't it confirmed? The borrower is told."
        submitLabel="Save"
        destructive
        onClose={() => setDeclining(null)}
        onSubmit={async (reason) => {
          if (!declining) return;
          await call(`/finance/repayments/${declining.id}/`, { method: "POST", body: JSON.stringify({ action: "decline", reason }) });
          toast("Not confirmed");
          onChanged();
        }}
      />
      <ReasonSheet
        open={Boolean(forgiving)}
        title="Forgive or write off"
        intro={forgiving ? `${money(forgiving.outstanding, forgiving.currency)} left on ${forgiving.counterparty}'s loan won't be paid back.` : undefined}
        prompt="Why?"
        submitLabel="Write it off"
        destructive
        onClose={() => setForgiving(null)}
        onSubmit={async (reason) => {
          if (!forgiving) return;
          await call(`${base}/loans/${forgiving.id}/`, { method: "POST", body: JSON.stringify({ action: "write_off", reason }) });
          toast("Written off");
          onChanged();
        }}
      />
    </>
  );
}

/** The person's own accounts; an approver standing in for a keeper who is the borrower keeps none, so they see them all. */
function payInto(accounts: Account[]) {
  const own = movable(accounts);
  return own.length ? own : places(accounts);
}

function RepaySheet({ value, base, accounts, onClose, onDone }: { value: { loan: LoanRow; report?: Report } | null; base: string; accounts: Account[]; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const usable = value ? payInto(accounts).filter((a) => a.currency === value.loan.currency) : [];
  const [account, setAccount] = useState("");
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(toDateParam(new Date()));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Each loan or report starts clean: nothing is kept from the last one opened.
  const openedFor = `${value?.loan.id || ""}/${value?.report?.id || ""}`;
  useEffect(() => {
    setAccount("");
    setAmount("");
    setDate(toDateParam(new Date()));
    setError(null);
  }, [openedFor]);
  if (!value) return null;
  const into = account || usable[0]?.id || "";
  const reported = value.report;
  return (
    <Sheet open title={reported ? "Confirm the repayment" : "Record a repayment"} onClose={onClose}>
      <Meta style={{ marginBottom: 12 }}>
        {reported
          ? `${money(reported.amount, value.loan.currency)} paid ${formatDate(reported.paid_on)}${reported.note ? ` (${reported.note})` : ""}. Which account did it go into?`
          : `${value.loan.counterparty} has ${money(value.loan.outstanding, value.loan.currency)} left to pay back.`}
      </Meta>
      {usable.length > 1 ? (
        <>
          <Meta style={{ marginBottom: 2 }}>Into which account</Meta>
          <Chips label="Account" value={into} onChange={setAccount} options={usable.map((a) => ({ id: a.id, label: a.name }))} />
          <View style={{ height: 12 }} />
        </>
      ) : null}
      {!reported ? (
        <>
          <MoneyField label={`How much (${value.loan.currency})`} value={amount} onChangeText={setAmount} placeholder="0.00" error={error} />
          <DateField label="When" value={date} onChange={setDate} max={toDateParam(new Date())} />
        </>
      ) : error ? <Meta style={{ marginBottom: 8 }}>{error}</Meta> : null}
      <PrimaryButton
        label={reported ? "Confirm" : "Record"}
        busy={busy}
        onPress={async () => {
          if (!into) return setError("This fund has no account in that currency.");
          if (!reported && !isAmount(amount)) return setError("Write the amount, e.g. 120 or 120.50.");
          if (!reported && !ISO_DATE.test(date)) return setError("Write the date as day/month/year.");
          setBusy(true);
          setError(null);
          try {
            if (reported) {
              await call(`/finance/repayments/${reported.id}/`, { method: "POST", body: JSON.stringify({ action: "confirm", account_id: into }) });
            } else {
              await call(`${base}/loans/${value.loan.id}/`, { method: "POST", body: JSON.stringify({ action: "repay", account_id: into, amount: amount.trim(), date: date.trim() }) });
            }
            toast(reported ? "Confirmed" : "Recorded");
            onClose();
            onDone();
          } catch (e) {
            setError(errorText(e));
          } finally {
            setBusy(false);
          }
        }}
      />
    </Sheet>
  );
}
