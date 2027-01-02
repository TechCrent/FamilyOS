/** D07 finance: shapes, money wording and the actions a member may take. Mirrors the console; the server decides. */

export type Access = {
  summary: boolean; view: boolean; manage: boolean; approve: boolean; owner: boolean; via_emergency: boolean;
  /** Keeps at least one of its accounts. */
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
  default_account_id?: string | null;
  approvers?: Who[];
  approvers_from?: "fund" | "family" | null;
};

export type Account = { id: string; name: string; account_type: string; currency: string; status: string; balance: string | null; masked_reference: string | null; institution_name: string;
  /** Who holds this money; none in a personal book. */
  keeper?: Who | null;
  /** A relative who has the money but doesn't use the app, and who records it for them. */
  held_by?: Who | null;
  recorders?: Who[];
  /** Whose yes waiting money needs: the keeper, or any one recorder. */
  answers?: string | null;
  /** Its bank or mobile money network, and the charges set for this account alone (null: the provider's usual ones). */
  provider_id?: string | null;
  charge_rates?: import("./charges").Rates | null;
  /** Inside a multi-account: which one. */
  parent_id?: string | null;
  /** A multi-account's: where the money really is. */
  places?: Account[];
  /** Money recorded here by this person counts at once. */
  may_move?: boolean;
  is_mine?: boolean;
  /** Its new keeper hasn't confirmed it yet. */
  handover?: { id: string; to: string | null; to_id: string; immediate: boolean } | null;
};
export type Category = { id: string; code: string; name: string; kind: string; system: boolean };
export type Book = Entity & {
  accounts: Account[];
  categories: Category[];
  /** Left out for under-18s. */
  month: { month: string; income: string; spent: string; net: string; expected_income: string } | null;
  counts?: { waiting_for_keepers?: number };
  holders?: { id: string | null; name: string | null; accounts: { id: string; name: string }[]; totals: { currency: string; amount: string }[] }[];
};

type TxActions = { arrive: boolean; edit: boolean; cancel: boolean; confirm?: boolean; decline?: boolean; withdraw?: boolean; reverse?: boolean; dispute?: boolean;
  /** The bank or mobile money charge on it can be added, changed or removed. */
  charge?: boolean };
/** The charge that goes with a money-out record, and which record a charge belongs to. */
export type TxCharge = { id: string; amount: string; movement?: string | null };
export type ChargeOf = { id: string; reference: string };
/** Money recorded in, or moved to, an account you keep: it counts once you confirm it. */
export type WaitingTx = { id: string; reference: string; entity_id: string; fund: string; kind: string; amount: string; currency: string; date: string;
  description: string; counterparty: string | null; account: string; to_account: string | null; by: string | null; actions: TxActions; charge?: TxCharge | null };
export type Handover = { id: string; account_id: string; account: string; entity_id: string; fund: string; from: string | null; to: string | null;
  reason: string; immediate: boolean; status: string; balances: { account_id: string; name: string; currency: string; recorded: string; counted: string | null }[];
  can_confirm: boolean; can_decline: boolean; can_cancel: boolean };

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
  /** What this person may do with it. */
  actions?: TxActions;
  /** Its bank or mobile money charge, when it has one. A charge is its own money out, joined to this record. */
  charge?: TxCharge | null;
  /** Set on a charge itself: the record it belongs to. */
  charge_of?: ChargeOf | null;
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
  from_account_id?: string | null;
  payee: string;
  description: string;
  required_approvals: number;
  approvals: { approver: string; decision: string; reason: string }[];
  prepared_by: string;
  prepared_by_me: boolean;
  /** What this person may do with it now, from the server: approve, reject, initiate, settle, fail, cancel. Older servers don't send it. */
  actions?: string[];
  /** An approved claim: any keeper of the fund releases it, from one of these accounts of theirs (empty for anyone else). */
  waits_for_keeper?: boolean;
  release_from?: { id: string; name: string }[];
  /** The keeper releasing it is the person it goes to. */
  to_you?: boolean;
  dispute?: import("./disputes").DecisionDispute | null;
};

/** Words for a payment that's still open. */
export function paymentStage(p: Pick<Payment, "status" | "waits_for_keeper"> & { release_from?: unknown[] }) {
  if (p.waits_for_keeper) return p.release_from?.length ? "Ready to release" : "Waiting for a keeper";
  return p.status === "initiated" ? "Sent, confirm it arrived" : "Ready to send";
}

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
  dispute?: import("./disputes").DecisionDispute | null;
};

export type DueNotice = { id: string; status: "waiting" | "declined"; amount: string; paid_on: string; reason: string; keeper?: string | null };
export type Due = { id: string; fund: string; plan: string; due_on: string; outstanding: string; amount_due: string; status: string; overdue: boolean; currency: string; reason: string;
  /** You said you'd paid: waiting for the keeper to confirm, or why they didn't. */
  notice?: DueNotice | null;
  accounts?: { id: string; name: string; keeper: string | null; held_by?: string | null; default: boolean }[] };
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
  to_confirm?: WaitingTx[];
  handovers?: Handover[];
  /** Approved payments this person sends or confirms from an account they keep. */
  /** Money others sent for this person to record, and what this person sent. Older servers send neither. */
  submissions_to_confirm?: import("./submissions").Submission[];
  submissions_sent?: import("./submissions").Submission[];
  payments_to_send?: { id: string; entity_id: string; fund: string; reference: string; status: string; amount: string; currency: string; payee: string; description: string; from_account: string; actions: string[]; waits_for_keeper?: boolean; release_from?: { id: string; name: string }[]; to_you?: boolean }[];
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

/** Passes every amount inside a sentence through `mask`: "repaid GHS 1,500.00 (interest 449.75)" → "repaid GHS ***** (interest *****)". */
export const maskFigures = (text: string, mask: (amount: string) => string): string =>
  text.replace(/(?:[A-Z]{3} )?\d[\d,]*\.\d{2}(?![\d%])/g, (amount) => mask(amount));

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

/** What the payment list may offer this person. The server sends the list (`actions`), worked out by the same checks that enforce it;
 * only an older server leaves it out, and then only approving and rejecting are offered. */
export function paymentActions(p: Pick<Payment, "status" | "prepared_by_me"> & { actions?: string[] }, access: Pick<Access, "approve">) {
  if (Array.isArray(p.actions)) {
    const has = (a: string) => p.actions!.includes(a);
    return { approve: has("approve"), reject: has("reject"), send: has("initiate"), paid: has("settle"), failed: has("fail"), cancel: has("cancel") };
  }
  const canDecide = p.status === "pending_approval" && access.approve && !p.prepared_by_me;
  return { approve: canDecide, reject: canDecide, send: false, paid: false, failed: false, cancel: false };
}

/** A payment that needs this person to do something now: decide it, or send it from the account they keep. */
export function paymentNeedsYou(p: Pick<Payment, "status" | "prepared_by_me"> & { actions?: string[] }, access: Pick<Access, "approve">) {
  const a = paymentActions(p, access);
  return a.approve || a.send || a.paid;
}

/** A valid positive amount with at most two decimals, as the server expects. */
export function isAmount(value: string) {
  return /^\d+(\.\d{1,2})?$/.test(value.trim()) && Number(value) > 0;
}

/** Plain words for an access level, e.g. "You manage it". */
export function accessWords(a: Access) {
  if (a.owner) return "Yours";
  if (a.guardian) return "You look after it";
  if (a.manage) return a.keeper ? "You manage it and look after some of its money" : "You manage it";
  if (a.keeper) return "You look after some of its money";
  if (a.approve) return "You approve releases";
  if (a.member) return "You're linked to it";
  if (a.view) return "You can see it";
  return "Summary only";
}

/** "GHS 4,300.00 · USD 20.00": the main currency first, the others listed, never added together. */
export function perCurrency(rows: { currency: string; amount: string }[]): string {
  const shown = rows.filter((r) => Number(r.amount) !== 0);
  return shown.length ? shown.map((r) => money(r.amount, r.currency)).join(" · ") : "None";
}

/** How the funds split between kinds of book, for the bar. Empty when it can't be drawn truly: more than one currency, or a balance below zero. */
export function fundShares<G extends string>(groups: { group: G; currencies: { currency: string; held: string }[] }[]): { group: G; share: number }[] {
  const rows = groups.flatMap((g) => g.currencies.filter((c) => Number(c.held) !== 0).map((c) => ({ group: g.group, currency: c.currency, held: Number(c.held) })));
  if (new Set(rows.map((r) => r.currency)).size !== 1 || rows.some((r) => !(r.held > 0))) return [];
  const all = rows.reduce((sum, r) => sum + r.held, 0);
  return rows.map((r) => ({ group: r.group, share: r.held / all }));
}
