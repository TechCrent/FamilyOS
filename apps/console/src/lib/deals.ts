/**
 * One-off deals in the console: shapes and rules. The console sees family deals only (a private deal never reaches it), records
 * money and names who runs a deal, and never approves a payment. A button shows only when the server's `can` names it, and an
 * amount that is null reads "Hidden".
 */
import { placesOf, type FundAccount } from "./fundAccounts.ts";
import { amountText, hideAmount, signTone, toned, toneClass, type Tone } from "./moneyPages.ts";
import type { PlaceFields } from "./place";

export { amountText, hideAmount, signTone, toned, toneClass };

export type DealStatus = "draft" | "open" | "closing" | "closed" | "cancelled";
export type Split = "money" | "equal" | "agreed";
export type DealRow = PlaceFields & {
  id: string; public_id: string; name: string; what: string; ownership: "private" | "family"; status: DealStatus; status_label: string;
  currency: string; starts_on: string | null; ends_on: string | null; holder: "us" | "partner"; holder_label: string; run_by_name: string | null;
  amounts_hidden: boolean; business_id: string | null; expected_return?: string | null; put_in_total?: string; money_back?: string; in_progress?: string;
};
export type DealPartner = {
  id: string; name: string; ours: boolean; person_id: string | null; family: boolean; agreed: boolean; confirmed: boolean; percent: string | null;
  dispute_note: string; put_in: string | null;
};
export type DealMove = {
  id: string; seq: number; kind: string; kind_label: string; status: string; status_label: string; amount: string | null; currency: string; date: string;
  partner_name: string | null; partner_ours?: boolean | null; note: string; reason: string; created_at: string; account_name: string | null; recorded_by: string | null; undone: boolean;
  /** The charge paid with it, when there is one. */
  charge?: string | null;
};
export type DealDetail = DealRow & {
  profit_split: Split; loss_split: Split; notes: string; partners: DealPartner[]; moves: DealMove[];
  closing?: { figures: { sides: { partner_id: string; name: string; put_in: string; share: string; gets: string }[]; money_back: string; put_in_total: string; profit: string } | null; waiting_for: string[]; approved_by: string } | null;
  book?: { id: string; name: string; account_id: string | null; account_name: string; used_by_places?: number };
  disputes?: { partner: string; note: string }[];
};

export const STATUS_FILTERS: { id: string; label: string }[] = [
  { id: "", label: "Any status" }, { id: "open", label: "Open" }, { id: "closing", label: "Being closed" }, { id: "closed", label: "Closed" }, { id: "cancelled", label: "Cancelled" },
];
export const SPLIT_CHOICES: { value: Split; label: string }[] = [
  { value: "money", label: "By the money put in" }, { value: "equal", label: "Equal parts" }, { value: "agreed", label: "Percentages we agreed" },
];
export const HOLDER_CHOICES = [{ value: "us", label: "We hold the money" }, { value: "partner", label: "A partner holds it" }];

export const dealCan = (x: { can?: string[] } | null | undefined, action: string): boolean => Boolean(x?.can?.includes(action));

/** Colour and sign, as everywhere in Finance: + and green for money that comes to us, − and red for money that leaves us. Records that
 * were undone or refused, and a partner's own money (it never touches our account), have no colour and no sign. */
export type DealTone = Tone;
const LEAVES = ["cost", "share_paid"];

/** A move that sends money out of an account, which may cost a charge. Money back and a settling never does. */
export const movesMoneyOut = (kind: string): boolean => kind === "put_in" || LEAVES.includes(kind);

/** The accounts a deal's money may go through: open places in the deal's own currency (never a multi-account itself). */
export function dealAccounts(accounts: FundAccount[] | undefined | null, currency: string): { id: string; name: string }[] {
  return placesOf(accounts || []).filter((a) => a.currency === currency).map((a) => ({ id: a.id, name: a.name }));
}

export function moveTone(m: Pick<DealMove, "kind" | "status" | "undone" | "partner_ours">, profit?: string | null): DealTone {
  if (m.undone || m.status === "declined" || m.status === "withdrawn") return "move";
  if (m.kind === "put_in") return m.partner_ours === false ? "move" : "out";
  if (LEAVES.includes(m.kind)) return "out";
  if (m.kind === "money_back") return "in";
  if (m.kind === "settle") return signTone(profit);
  return "move";
}
/** What a money record is, without its amount (that stands on its own, coloured). */
export function moveTitle(m: Pick<DealMove, "kind_label" | "partner_name">): string {
  return [m.kind_label, m.partner_name].filter(Boolean).join(" · ");
}
/** What the console may record: money put in, a cost, money back. Paying a share is left to the people who run the deal. */
export function moneyChoices(d: Pick<DealDetail, "can">): { value: string; label: string; line: string }[] {
  if (!dealCan(d, "add_money")) return [];
  return [
    { value: "put_in", label: "Money put in", line: "Money put into the deal." },
    { value: "cost", label: "An extra cost", line: "Paid from our account. It counts as money we put in, so don't record the same money twice." },
    { value: "money_back", label: "Money back", line: "Money that came back from the deal." },
  ];
}

export function amountProblem(value: string): string | null {
  const v = value.trim();
  if (!v) return "Enter the amount.";
  return /^\d+(\.\d{1,2})?$/.test(v) && Number(v) > 0 ? null : "Enter an amount above zero, such as 1500 or 1500.50.";
}

export function moveLine(m: Pick<DealMove, "kind_label" | "amount" | "currency" | "partner_name" | "status" | "status_label" | "undone">): string {
  const parts = [m.kind_label, m.partner_name, amountText(m.amount, m.currency)];
  if (m.status !== "recorded") parts.push(m.status_label);
  if (m.undone) parts.push("undone");
  return parts.filter(Boolean).join(" · ");
}

/** What the console sends to make a family deal: it never owns one, so it names the family member who runs it. */
export function createBody(v: { name: string; what: string; currency: string; holder: string; ends_on: string; profit_split: string; loss_split: string; run_by_person_id: string }) {
  const body: Record<string, unknown> = {
    ownership: "family", name: v.name.trim(), currency: v.currency.trim().toUpperCase(), holder: v.holder || "us",
    profit_split: v.profit_split || "money", loss_split: v.loss_split || "money", run_by_person_id: v.run_by_person_id, partners: [],
  };
  if (v.what.trim()) body.what = v.what.trim();
  if (v.ends_on.trim()) body.ends_on = v.ends_on.trim();
  return body;
}

export function dealFacts(d: Pick<DealRow, "ownership" | "run_by_name" | "put_in_total" | "currency" | "amounts_hidden" | "holder_label">, show: (v: string) => string = (v) => v): string[] {
  return [d.ownership === "private" ? "Private" : "Family", d.run_by_name ? `Run by ${d.run_by_name}` : "No one runs it yet", d.amounts_hidden ? null : `${show(amountText(d.put_in_total, d.currency))} put in`].filter((x): x is string => Boolean(x));
}
