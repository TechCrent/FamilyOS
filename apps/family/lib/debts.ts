/**
 * Debts between people. Types for what the server sends, and the sums the split screen shows while someone types.
 * The server does the real sums; these only keep the screen honest. Money is counted in cents (whole numbers), never floats.
 */

export type DebtActions = {
  answer: boolean; edit: boolean; withdraw: boolean; repay: boolean; forgive: boolean; change: boolean;
  dispute: boolean; close_dispute: boolean; remind: boolean; add_to_book: boolean;
};

export type SplitShare = { debt_id: string; who: string; amount: string; status: string; outside: boolean };
export type SplitView = { id: string; total: string; currency: string; paid_by: string; payer_share?: string; i_paid?: boolean; shares?: SplitShare[] };

export type Debt = {
  id: string; side: "lender" | "borrower"; other: string; other_person_id: string | null; outside: boolean;
  amount: string; currency: string; reason: string; happened_on: string; pay_back_by: string | null;
  status: string; status_label: string; decline_reason: string;
  paid: string; forgiven: string; waiting: string; left: string; overdue: boolean;
  i_added: boolean; needs_me: boolean; bucket: "needs_me" | "open" | "waiting" | "closed";
  dispute: { reason: string; mine: boolean; closed_by_me: boolean } | null;
  split: SplitView | null; in_my_book: boolean; actions: DebtActions;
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

/** "12.30" -> 1230 cents. Anything that isn't an amount is 0. */
export function toCents(text: string): number {
  const t = (text || "").trim();
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return 0;
  const [whole, frac = ""] = t.split(".");
  return Number(whole) * 100 + Number(frac.padEnd(2, "0"));
}

export function fromCents(n: number): string {
  const sign = n < 0 ? "-" : "";
  const abs = Math.abs(Math.round(n));
  return `${sign}${Math.floor(abs / 100)}.${String(abs % 100).padStart(2, "0")}`;
}

/** Equal parts: each sharer's part rounded down to the cent; what is left over is the payer's (the server does the same). */
export function equalSplit(total: string, sharers: number, payerShares: boolean): { each: string; payer: string } | null {
  const cents = toCents(total);
  if (!cents || sharers < 1) return null;
  const each = Math.floor(cents / sharers);
  if (each < 1) return null;
  const others = each * (sharers - (payerShares ? 1 : 0));
  return { each: fromCents(each), payer: fromCents(cents - others) };
}

/** Exact amounts: how far the typed parts are from the total (0 = they add up). Positive = still to give out. */
export function exactGap(total: string, parts: string[]): number {
  return toCents(total) - parts.reduce((sum, p) => sum + toCents(p), 0);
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
