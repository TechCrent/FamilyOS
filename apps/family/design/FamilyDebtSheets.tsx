/** The forms of family debt: add a debt, record a repayment, correct a mistake. The server checks every rule again. */
import { ChoiceSheet, type ChoiceField } from "./ChoiceSheet";
import { useToast } from "./ui";
import { isAmount, money } from "@/lib/finance";
import { isRate, monthsWords, type DebtDetail, type DebtFund } from "@/lib/familyDebt";
import { toDateParam } from "@/lib/format";
import { useSession } from "@/lib/session";
import { chargeFrom } from "@/lib/charges";

export type Lender = { id: string; label: string };

const today = () => toDateParam(new Date());
const AMOUNT = (v: string) => (isAmount(v) ? null : "Write the amount, e.g. 1200 or 1200.50.");
const RATE = (v: string) => (isRate(v) ? null : "Write the yearly interest as a number from 0 to 100, e.g. 12.");
const MONTHS = (v: string) => (/^\d+$/.test(v) && Number(v) >= 1 && Number(v) <= 600 ? null : "Write the months as a whole number from 1 to 600.");

/** Who lent it: a family member from a list, or a name. */
function lenderFields(members: Lender[], kind: string, person: string, name: string): ChoiceField[] {
  return [
    { name: "lender_kind", label: "Who lent it?", kind: "choice", initial: kind, options: [{ id: "person", label: "A family member" }, { id: "name", label: "Someone else" }] },
    { name: "lender_person_id", label: "Which family member?", kind: "choice", required: true, initial: person, options: members, when: (v) => v.lender_kind === "person" },
    { name: "lender_name", label: "Name of the lender", required: true, initial: name, when: (v) => v.lender_kind === "name" },
  ];
}

function lenderBody(v: Record<string, string>): Record<string, string> {
  return v.lender_kind === "person" ? { lender_person_id: v.lender_person_id } : { lender_name: v.lender_name };
}

/** Add a debt: which fund, who lent it, how much, the interest, how it is paid back, and where the money went. */
export function AddDebtSheet({ open, funds, members, onClose, onDone }: { open: boolean; funds: DebtFund[]; members: Lender[]; onClose: () => void; onDone: (id: string) => void }) {
  const { call } = useSession();
  const toast = useToast();
  if (!funds.length) return null;
  const one = funds.length === 1;
  const fundOf = (v: Record<string, string>) => (one ? funds[0].id : v.fund_id);
  const fields: ChoiceField[] = [
    ...(one ? [] : [{ name: "fund_id", label: "Which fund borrowed it?", kind: "choice" as const, required: true, initial: funds[0].id, options: funds.map((f) => ({ id: f.id, label: f.name })) }]),
    ...lenderFields(members, members.length ? "person" : "name", "", ""),
    { name: "into", label: "Where did the money go?", kind: "choice", initial: "account", options: [{ id: "account", label: "Into an account" }, { id: "existing", label: "A debt we already had" }] },
    ...funds.map((f): ChoiceField => ({ name: `account_${f.id}`, label: "Which account?", kind: "choice", required: true, initial: f.accounts[0]?.id || "",
      options: f.accounts.map((a) => ({ id: a.id, label: a.name })), when: (v) => v.into === "account" && fundOf(v) === f.id })),
    { name: "amount", label: "How much was borrowed", money: true, required: true, check: AMOUNT, when: (v) => v.into === "account" },
    { name: "date", label: "When it came in", kind: "date", initial: today(), required: true, when: (v) => v.into === "account" },
    { name: "amount_existing", label: "How much is still owed", money: true, required: true, check: AMOUNT, when: (v) => v.into === "existing",
      hint: "No money is put in any account, and it isn't counted as income." },
    { name: "owed_since", label: "Owed since", kind: "date", initial: today(), required: true, when: (v) => v.into === "existing" },
    { name: "rate", label: "Yearly interest (%)", initial: "0", required: true, check: RATE, keyboard: "decimal-pad", hint: "0 if there is none." },
    { name: "plan", label: "How will it be paid back?", kind: "choice", initial: "none",
      options: [{ id: "instalments", label: "Monthly payments" }, { id: "date", label: "One date" }, { id: "none", label: "No date" }] },
    { name: "term_months", label: "How many months", required: true, check: MONTHS, keyboard: "numbers-and-punctuation", when: (v) => v.plan === "instalments" },
    { name: "first_due_on", label: "First payment date", kind: "date", initial: today(), required: true, when: (v) => v.plan === "instalments" },
    { name: "repay_by", label: "Pay it back by", kind: "date", initial: today(), required: true, when: (v) => v.plan === "date" },
    { name: "purpose", label: "What was it for? (optional)", initial: "" },
  ];
  return (
    <ChoiceSheet open={open} title="Add a family debt" intro="Money the family has borrowed. It adds to what the fund owes, not to what it holds." fields={fields}
      submitLabel="Add the debt" onClose={onClose}
      onSubmit={async (v) => {
        const existing = v.into === "existing";
        const made = await call<{ id: string }>("/finance/family-debt/", { method: "POST", body: JSON.stringify({
          fund_id: fundOf(v), ...lenderBody(v), into: v.into, amount: existing ? v.amount_existing : v.amount, rate: v.rate, plan: v.plan,
          term_months: v.term_months || undefined, first_due_on: v.plan === "instalments" ? v.first_due_on : undefined, repay_by: v.plan === "date" ? v.repay_by : undefined,
          purpose: v.purpose, account_id: existing ? undefined : v[`account_${fundOf(v)}`], date: existing ? undefined : v.date, owed_since: existing ? v.owed_since : undefined }) });
        toast("Debt added");
        onDone(made.id);
      }} />
  );
}

/** A repayment, in parts. Interest due is taken first. */
export function RepaySheet({ debt, onClose, onDone }: { debt: DebtDetail | null; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  if (!debt) return null;
  const accounts = debt.accounts;
  const interest = Number(debt.interest_due) > 0 ? ` ${money(debt.interest_due, debt.currency)} of interest is due today and is taken first.` : "";
  return (
    <ChoiceSheet open title={`Repay ${debt.lender}`} intro={`${money(debt.left, debt.currency)} is left.${interest} You can pay part of it.`} submitLabel="Record the repayment"
      fields={[
        { name: "account_id", label: "Paid from", kind: "choice", required: true, initial: accounts[0]?.id || "", options: accounts.map((a) => ({ id: a.id, label: a.name })) },
        { name: "amount", label: `How much (${debt.currency})`, money: true, required: true, check: AMOUNT },
        { name: "date", label: "When", kind: "date", initial: today(), required: true },
        { name: "charge", label: "Charge", kind: "charge", charge: { account: (v) => v.account_id, amount: (v) => v.amount, currency: debt.currency } },
      ]}
      onClose={onClose}
      onSubmit={async (v) => {
        await call(`/finance/family-debt/${debt.id}/repay/`, { method: "POST", body: JSON.stringify({ account_id: v.account_id, amount: v.amount, date: v.date, ...chargeFrom(v) }) });
        toast("Repayment recorded");
        onDone();
      }} />
  );
}

/** Correct a mistake: the lender, purpose, interest and dates, with a reason. It stays in the history. */
export function EditDebtSheet({ debt, members, onClose, onDone }: { debt: DebtDetail | null; members: Lender[]; onClose: () => void; onDone: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  if (!debt) return null;
  const hasMember = Boolean(debt.lender_person_id) && members.some((m) => m.id === debt.lender_person_id);
  const fields: ChoiceField[] = [
    ...lenderFields(members, hasMember ? "person" : "name", debt.lender_person_id || "", hasMember ? "" : debt.lender),
    { name: "purpose", label: "What was it for?", initial: debt.purpose },
    ...(debt.status === "active" ? [{ name: "rate", label: "Yearly interest (%)", initial: debt.rate, required: true, check: RATE, keyboard: "decimal-pad" as const,
      hint: "A new rate counts from the date interest was last paid." }] : []),
    ...(debt.status === "active" && debt.term_months ? [{ name: "first_due_on", label: `First payment date (${monthsWords(debt.term_months)})`, kind: "date" as const, initial: debt.first_due_on || today() }] : []),
    ...(debt.status === "active" && !debt.term_months ? [{ name: "repay_by", label: "Pay it back by (clear it for no date)", kind: "date" as const, initial: debt.repay_by || "" }] : []),
    { name: "reason", label: "Why are you changing it?", required: true, multiline: true },
  ];
  return (
    <ChoiceSheet open title="Correct this debt" intro="Only the lender, purpose, interest and dates. What was borrowed and repaid stay as recorded." fields={fields} submitLabel="Save the change"
      onClose={onClose}
      onSubmit={async (v) => {
        const body: Record<string, string> = { reason: v.reason, ...lenderBody(v), purpose: v.purpose };
        if (v.rate !== undefined) body.rate = v.rate;
        if (v.first_due_on !== undefined) body.first_due_on = v.first_due_on;
        if (v.repay_by !== undefined) body.repay_by = v.repay_by;
        await call(`/finance/family-debt/${debt.id}/edit/`, { method: "POST", body: JSON.stringify(body) });
        toast("Changed");
        onDone();
      }} />
  );
}
