/** D07 finance: shapes, money wording and the actions a member may take. Mirrors the console; the server decides. */

export type Access = {
  summary: boolean; view: boolean; manage: boolean; approve: boolean; owner: boolean; via_emergency: boolean;
  /** Holds this fund's money. */
  keeper?: boolean;
  /** Linked to the fund: may ask it for money. */
  member?: boolean;
  /** Under 18: the server leaves amounts out. */
  minor?: boolean;
  /** Looks after the child whose own book this is. */
  guardian?: boolean;
};
export type Who = { id: string; name: string | null };

export type Entity = {
  id: string;
  name: string;
  entity_type: string;
  entity_type_label: string;
  primary_currency: string;
  personal: boolean;
  /** Whose own book it is. */
  owner_id?: string | null;
  purpose: string;
  restricted: boolean;
  status: string;
  access: Access;
  keeper?: Who | null;
  second_keeper?: Who | null;
  default_account_id?: string | null;
  approvers?: Who[];
  approvers_from?: "fund" | "family" | null;
};

export type Account = { id: string; name: string; account_type: string; currency: string; status: string; balance: string | null; masked_reference: string | null; institution_name: string };
export type Category = { id: string; code: string; name: string; kind: string; system: boolean };
export type Book = Entity & {
  accounts: Account[];
  categories: Category[];
  /** Left out for under-18s. */
  month: { month: string; income: string; spent: string; net: string; expected_income: string } | null;
};

export type Tx = {
  id: string;
  direction: "in" | "out" | "move";
  reference: string;
  kind: string;
  kind_label: string;
  status: string;
  date: string;
  /** Left out for under-18s. */
  amount: string | null;
  currency: string;
  description: string;
  account: string;
  account_id?: string;
  category: string | null;
  counterparty: string | null;
  status_reason?: string;
  /** Expected money (phase 3): what this person may do with it. */
  actions?: { arrive: boolean; edit: boolean; cancel: boolean };
  revisions?: { at: string; by: string | null; action: string; reason: string; changes: Record<string, [unknown, unknown]> }[];
};

export type Payment = {
  id: string;
  reference: string;
  kind: string;
  status: string;
  amount: string;
  currency: string;
  from_account: string;
  payee: string;
  description: string;
  required_approvals: number;
  approvals: { approver: string; decision: string; reason: string }[];
  prepared_by: string;
  prepared_by_me: boolean;
};

export type ClaimRow = {
  id: string;
  reference: string;
  claimant: string;
  category: string;
  amount: string;
  currency: string;
  spent_on: string;
  description: string;
  status: string;
  approved_amount: string | null;
  decision_reason: string;
};

export type DueNotice = { id: string; status: "waiting" | "declined"; amount: string; paid_on: string; reason: string };
export type Due = { id: string; fund: string; plan: string; due_on: string; outstanding: string; amount_due: string; status: string; overdue: boolean; currency: string; reason: string;
  /** You said you'd paid: waiting for the keeper to confirm, or why they didn't. */
  notice?: DueNotice | null };
export type MyClaim = { id: string; reference: string; entity: string; category: string; amount: string; currency: string; spent_on: string; description: string; status: string; approved_amount: string | null; decision_reason: string };
export type MyLoan = import("@/design/FamilyLoans").LoanRow & { lender: string; schedule: { instalment: string; arrears: string } };
export type Mine = {
  dues: Due[];
  claims: MyClaim[];
  loans: MyLoan[];
  claimable: { id: string; name: string; categories: { id: string; name: string }[] }[];
  /** Money requests (phase 2): yours, the ones waiting for you, and funds you can ask. */
  requests: import("@/design/MoneyRequests").MoneyRequest[];
  requests_to_act: import("@/design/MoneyRequests").MoneyRequest[];
  requestable: { id: string; name: string; currency: string }[];
};

/** "GHS 1,250.00". Amounts arrive as decimal strings. */
export function money(amount: string | number | null | undefined, currency = "") {
  if (amount === null || amount === undefined || amount === "") return "–";
  const n = Number(amount);
  if (Number.isNaN(n)) return String(amount);
  const text = n.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return currency ? `${currency} ${text}` : text;
}

/** How a record's amount is coloured: in green, out red, moves neutral, expected lighter (phase 5). */
export function txTone(t: Pick<Tx, "direction" | "status">): "in" | "out" | "move" | "expected" {
  if (t.status === "expected") return "expected";
  return t.direction;
}

/** "+GHS 40.00", "−GHS 12.00", or the plain amount for a move between accounts. */
export function signedMoney(t: Pick<Tx, "direction" | "amount" | "currency">) {
  if (t.amount === null) return "";
  const sign = t.direction === "out" ? "−" : t.direction === "in" ? "+" : "";
  return `${sign}${money(t.amount, t.currency)}`;
}

/**
 * A hidden balance: the currency stays, the figure becomes asterisks. Always the same number
 * of them, and no sign, so neither the size nor the direction shows. "−GHS 1,250.00" →
 * "GHS *****"; several totals ("GHS 10.00 · USD 5.00") are each hidden.
 */
export function hideAmount(text: string): string {
  return text
    .split(" · ")
    .map((part) => {
      const code = /[A-Z]{3}/.exec(part)?.[0];
      return code ? `${code} *****` : "*****";
    })
    .join(" · ");
}

/** Sums per currency, e.g. ["GHS 300.00", "USD 20.00"]; null when there is nothing. */
export function totals(rows: { amount: string; currency: string }[]): string[] | null {
  const sums = new Map<string, number>();
  for (const r of rows) {
    const n = Number(r.amount);
    if (!Number.isNaN(n)) sums.set(r.currency, (sums.get(r.currency) || 0) + n);
  }
  const out = [...sums.entries()].filter(([, v]) => v !== 0).map(([c, v]) => money(v, c));
  return out.length ? out : null;
}

/** What the payment list may offer this person (the server enforces the real rule: no approving your own). */
export function paymentActions(p: Pick<Payment, "status" | "prepared_by_me">, access: Pick<Access, "approve">) {
  const canDecide = p.status === "pending_approval" && access.approve && !p.prepared_by_me;
  return { approve: canDecide, reject: canDecide };
}

/** A valid positive amount with at most two decimals, as the server expects. */
export function isAmount(value: string) {
  return /^\d+(\.\d{1,2})?$/.test(value.trim()) && Number(value) > 0;
}

/** Plain words for an access level, e.g. "You manage it". */
export function accessWords(a: Access) {
  if (a.owner) return "Yours";
  if (a.guardian) return "You look after it";
  if (a.keeper) return "You hold this money";
  if (a.approve) return "You approve releases";
  if (a.manage) return "You manage it";
  if (a.member) return "You're linked to it";
  if (a.approve) return "You approve payments";
  if (a.view) return "You can see it";
  return "Summary only";
}
