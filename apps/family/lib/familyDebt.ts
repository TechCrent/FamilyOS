/** Family debt: money the family has borrowed. The server decides who may do what (`actions`). */

export type DebtActions = { repay: boolean; edit: boolean; let_go: boolean; cancel: boolean; undo: boolean };

export type DebtPayment = { id: string; paid_on: string; amount: string; principal: string; interest: string; account: string; by: string | null; undone: boolean };

export type DebtRow = {
  id: string;
  reference: string;
  lender: string;
  lender_person_id: string | null;
  fund: { id: string; name: string };
  currency: string;
  purpose: string;
  status: string;
  settled: boolean;
  borrowed: string;
  repaid: string;
  left: string;
  forgiven: string;
  interest_due: string;
  interest_paid: string;
  owed_now: string;
  rate: string;
  term_months: number | null;
  first_due_on: string | null;
  repay_by: string | null;
  instalment: string | null;
  next: { on: string; amount: string } | null;
  overdue: boolean;
  progress: string;
  opening: boolean;
  owed_since: string | null;
  agreement_document_id: string | null;
  reason: string;
  recorded_by: string | null;
  recorded_on: string;
  waiting: { id: string; what: string } | null;
  actions: DebtActions;
};

export type DebtDetail = DebtRow & {
  payments: DebtPayment[];
  history: { at: string; text: string; by: string | null }[];
  accounts: { id: string; name: string }[];
};

export type DebtFund = { id: string; name: string; currency: string; accounts: { id: string; name: string }[] };

export type DebtOverview = {
  totals: { currency: string; owed: string }[];
  open: DebtRow[];
  paid: DebtRow[];
  funds: DebtFund[];
};

/** "10 months", "1 month". */
export function monthsWords(n: number): string {
  return `${n} ${n === 1 ? "month" : "months"}`;
}

/** A number that can be a yearly interest: 0 to 100, up to 4 decimals. */
export function isRate(value: string): boolean {
  const v = value.trim().replace(/,/g, "");
  return /^\d+(\.\d{1,4})?$/.test(v) && Number(v) <= 100;
}
