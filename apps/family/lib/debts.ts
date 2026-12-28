/**
 * Debts between people. Types for what the server sends; it does the sums.
 */

export type DebtActions = {
  answer: boolean; edit: boolean; withdraw: boolean; repay: boolean; forgive: boolean; change: boolean;
  dispute: boolean; close_dispute: boolean; remind: boolean; add_to_book: boolean;
};

export type Debt = {
  id: string; side: "lender" | "borrower"; other: string; other_person_id: string | null; outside: boolean;
  amount: string; currency: string; reason: string; happened_on: string; pay_back_by: string | null;
  status: string; status_label: string; decline_reason: string;
  paid: string; forgiven: string; waiting: string; left: string; overdue: boolean;
  i_added: boolean; needs_me: boolean; bucket: "needs_me" | "open" | "waiting" | "closed";
  dispute: { reason: string; mine: boolean; closed_by_me: boolean } | null;
  in_my_book: boolean; actions: DebtActions;
};

export type DebtRepayment = {
  id: string; amount: string; paid_on: string; note: string; status: string; status_label: string; forgiven: boolean; reason: string;
  by_me: boolean; can_answer: boolean; can_withdraw: boolean; can_add_to_book: boolean;
};
export type DebtChange = { id: string; amount: string | null; reason: string; pay_back_by: string | null; why: string; by_me: boolean; status: string };
export type Place = { id: string; name: string; currency: string };
export type DebtDetail = Debt & { repayments: DebtRepayment[]; changes: DebtChange[]; book_shared: boolean; events: { text: string; at: string }[]; places: Place[] };

export type CurrencyTotal = { currency: string; total: string };
export type PersonNet = { person: string; name: string; outside: boolean; net: { currency: string; amount: string }[] };
export type DebtOverview = { allowed: boolean; owe: CurrencyTotal[]; owed: CurrencyTotal[]; people: PersonNet[]; debts: Debt[] };
export type DebtPeople = { me: string | null; people: { person_id: string; name: string }[]; places: Place[] };

/** A new key for one tap of a Save button: the server does it once however many times it is sent. */
export function newKey(): string {
  const part = () => Math.random().toString(36).slice(2, 10);
  return `${Date.now().toString(36)}-${part()}${part()}`;
}

/** Debts of a kind, newest first as the server sent them. */
export function inBucket(debts: Debt[], bucket: Debt["bucket"]): Debt[] {
  return debts.filter((d) => d.bucket === bucket);
}

/** "Owes you", "You owe": a sentence for a net line. Green is owed to me. */
export function netWords(amount: string): "owed" | "owe" | "even" {
  const n = Number(amount);
  return n > 0 ? "owed" : n < 0 ? "owe" : "even";
}
