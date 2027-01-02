/**
 * One-off deals: shapes and rules for the phone and the family web app. A deal can be private or family. The server sends
 * what this person may do (`can`) and what they may read; a screen shows a button only when `can` names it, and an amount
 * that is null is shown as "Hidden" (a child's own share is never shown as 0).
 */

import { amountText } from "./amounts.ts";
import type { PlaceFields } from "./place";

export { amountText };

export type DealStatus = "draft" | "open" | "closing" | "closed" | "cancelled";
export type Split = "money" | "equal" | "agreed";
export type MoveKind = "put_in" | "cost" | "money_back" | "share_paid" | "settle" | "reverse" | "carried";

export type DealRow = PlaceFields & {
  id: string; public_id: string; name: string; what: string; ownership: "private" | "family"; status: DealStatus; status_label: string;
  currency: string; starts_on: string | null; ends_on: string | null; holder: "us" | "partner"; holder_label: string;
  run_by_name: string | null; amounts_hidden: boolean; business_id: string | null; my_access?: string[];
  expected_return?: string | null; put_in_total?: string; money_back?: string; in_progress?: string;
};
export type DealPartner = {
  id: string; name: string; ours: boolean; person_id: string | null; family: boolean; mine: boolean; agreed: boolean; confirmed: boolean;
  has_proof: boolean; needs_proof?: boolean; proof_document_id: string | null; percent: string | null; dispute_note: string; disputed_at: string | null; put_in: string | null;
};
export type DealMove = {
  id: string; seq: number; kind: MoveKind; kind_label: string; status: string; status_label: string; amount: string | null; currency: string; date: string;
  partner_id: string | null; partner_name: string | null; partner_ours?: boolean | null; note: string; reason: string; created_at: string; account_name: string | null;
  recorded_by: string | null; undone: boolean; is_undo: boolean; can_undo: boolean; can_confirm: boolean; can_withdraw: boolean;
  /** Its bank or mobile money charge, e.g. "4.00"; null or missing when none. */
  charge?: string | null;
};
export type ClosingSide = { partner_id: string; name: string; ours: boolean; put_in: string; share: string; gets: string };
export type ClosingFigures = { money_back: string; put_in_total: string; profit: string; currency: string; sides: ClosingSide[]; income: string };
export type DealDetail = DealRow & {
  profit_split: Split; loss_split: Split; notes: string; partners: DealPartner[]; moves: DealMove[]; waiting_moves?: DealMove[];
  investment?: { id: string; reference: string; name: string; capital: string; status: string };
  if_closed_now?: ClosingFigures | null;
  closing?: { figures: ClosingFigures | null; proposed_on: string | null; approved_by: string; posted: boolean;
    payouts: { partner_id: string; owed: string; paid: string; left: string }[]; waiting_for: string[] } | null;
  book?: { id: string; name: string; account_id: string | null; account_name: string };
  disputes?: { partner: string; note: string; at: string | null }[];
};
/** A money record waiting for this person as the account's keeper (GET deals/waiting/). */
export type WaitingMove = DealMove & { deal_id: string; deal_name: string };

export const STATUS_FILTERS: { id: "" | DealStatus; label: string }[] = [
  { id: "", label: "All" }, { id: "open", label: "Open" }, { id: "closing", label: "Being closed" }, { id: "closed", label: "Closed" }, { id: "cancelled", label: "Cancelled" },
];
export const SPLIT_CHOICES: { id: Split; label: string }[] = [
  { id: "money", label: "By the money put in" }, { id: "equal", label: "Equal parts" }, { id: "agreed", label: "Percentages we agreed" },
];
export const HOLDER_CHOICES: { id: "us" | "partner"; label: string }[] = [{ id: "us", label: "We hold the money" }, { id: "partner", label: "A partner holds it" }];

/** The server's list of actions: a button shows only when it names it. */
export function dealCan(x: { can?: string[] } | null | undefined, action: string): boolean {
  return Boolean(x?.can?.includes(action));
}

/** Colour and sign, as everywhere in Finance: + and green for money that comes to us, − and red for money that leaves us. Records that
 * were undone or refused, and a partner's own money (it never touches our account), have no colour and no sign. */
export type DealTone = "in" | "out" | "move";
const LEAVES = ["cost", "share_paid"];
export function moveTone(m: Pick<DealMove, "kind" | "status" | "undone"> & { partner_ours?: boolean | null }, profit?: string | null): DealTone {
  if (m.undone || m.status === "declined" || m.status === "withdrawn") return "move";
  if (m.kind === "put_in") return m.partner_ours === false ? "move" : "out";
  if (LEAVES.includes(m.kind)) return "out";
  if (m.kind === "money_back") return "in";
  if (m.kind === "settle") return signTone(profit);
  return "move";
}
/** A profit is green, a loss red, nothing at all neutral. */
export function signTone(value: string | null | undefined): DealTone {
  const n = Number(value ?? 0);
  return n > 0 ? "in" : n < 0 ? "out" : "move";
}
/** "+GHS 3,000.00" or "−GHS 500.00": the sign always goes with the colour, so it never depends on colour alone. */
export function toned(value: string | null | undefined, currency: string, tone: DealTone): string {
  if (value === null || value === undefined) return "Hidden";
  const text = amountText(String(value).replace(/^-/, ""), currency);
  return tone === "in" ? `+${text}` : tone === "out" ? `−${text}` : text;
}
/** What a money record is, without its amount (that stands on its own, coloured). */
export function moveTitle(m: Pick<DealMove, "kind_label" | "partner_name">): string {
  return [m.kind_label, m.partner_name].filter(Boolean).join(" · ");
}

/** The one thing to do next, shown as the main button; everything else is under More. */
export type DealMain = "agree" | "confirm" | "choose_book" | "add_money" | "pay_share" | "propose_close";
export function mainAction(d: Pick<DealDetail, "can" | "status">): DealMain | null {
  if (dealCan(d, "agree")) return "agree";
  if (d.status === "closing" && dealCan(d, "confirm")) return "confirm";
  if (dealCan(d, "choose_book")) return "choose_book";
  if (d.status === "closing" && dealCan(d, "pay_share")) return "pay_share";
  if (dealCan(d, "add_money")) return "add_money";
  return null;
}
export const MAIN_LABEL: Record<DealMain, string> = {
  agree: "Say yes to being a partner", confirm: "Confirm the figures", choose_book: "Choose the book", add_money: "Add money", pay_share: "Pay a share", propose_close: "Close the deal",
};

export type DealPage = "overview" | "money" | "partners" | "documents" | "more";
/** At most four pages and "More": a deal with no money or no partners to read has fewer. */
export function dealPages(d: Pick<DealDetail, "partners" | "moves" | "can">): DealPage[] {
  const out: DealPage[] = ["overview"];
  if (d.moves.length || dealCan(d, "add_money") || dealCan(d, "pay_share")) out.push("money");
  if (d.partners.length) out.push("partners");
  // Someone who sees the partners may open the deal's documents; a family member who sees only the basics may not.
  if (d.partners.length) out.push("documents");
  return out;
}

/** The deal's own actions on the More page, in order, from `can` only. Delete, make family, make private and who takes over are the places' (PlaceMore). */
export type DealMoreId = "edit" | "propose_close" | "undo" | "copy" | "to_business" | "change_runner" | "choose_book" | "cancel" | "leave" | "dispute";
const MORE_ORDER: DealMoreId[] = ["edit", "propose_close", "undo", "copy", "to_business", "change_runner", "choose_book", "dispute", "leave", "cancel"];
export function moreActions(d: Pick<DealDetail, "can" | "status">): DealMoreId[] {
  return MORE_ORDER.filter((id) => dealCan(d, id));
}
export const MORE_LABEL: Record<DealMoreId, string> = {
  edit: "Edit the deal", propose_close: "Close the deal", undo: "Undo the last money", copy: "Do it again", to_business: "Turn it into a business",
  change_runner: "Who runs it", choose_book: "Choose the book", cancel: "Call it off", leave: "I'm not a partner", dispute: "Something is wrong",
};

/** "Cancel" means two things: while the deal is being closed, it calls the closing off. */
export function cancelLabel(d: Pick<DealDetail, "status">): string {
  return d.status === "closing" ? "Call the closing off" : "Call the deal off";
}

/** The kinds the add-money sheet offers, from `can`. A partner who holds the money gets no account. */
export type MoneyChoice = { id: "put_in" | "cost" | "money_back" | "share_paid"; label: string; line: string };
export function moneyChoices(d: Pick<DealDetail, "can" | "status">): MoneyChoice[] {
  const out: MoneyChoice[] = [];
  if (dealCan(d, "add_money")) {
    out.push(
      { id: "put_in", label: "Money put in", line: "Money you or a partner put into the deal." },
      { id: "cost", label: "An extra cost", line: "Paid from our account. It counts as money we put in, so don't record the same money twice." },
      { id: "money_back", label: "Money back", line: "Money that came back from the deal." },
    );
  }
  if (dealCan(d, "pay_share")) out.push({ id: "share_paid", label: "Pay a share", line: "Pay a partner what they are owed after closing." });
  return out;
}

/** A plain-words problem with an amount typed, or null. */
export function amountProblem(value: string): string | null {
  const v = value.trim();
  if (!v) return "Enter the amount.";
  if (!/^\d+(\.\d{1,2})?$/.test(v) || Number(v) <= 0) return "Enter an amount above zero, such as 1500 or 1500.50.";
  return null;
}

/** Percentages of the family and its partners, when the split is "agreed": they must add up to 100. */
export function percentProblem(values: (string | null | undefined)[]): string | null {
  const given = values.filter((v) => v !== null && v !== undefined && v !== "");
  if (!given.length) return null;
  let total = 0;
  for (const v of given) {
    const n = Number(v);
    if (!/^\d+(\.\d{1,2})?$/.test(String(v)) || n < 0 || n > 100) return "A share is a percentage from 0 to 100.";
    total += n;
  }
  return total > 100.0001 ? "The percentages add up to more than 100." : null;
}

export type PartnerDraft = { key: string; person_id: string; name: string; percent: string };

/** What the make-a-deal sheet sends. Empty things are left out, so an older server is never sent something new. */
export function createPayload(f: {
  ownership: "private" | "family"; name: string; what: string; currency: string; holder: "us" | "partner"; profit_split: Split; loss_split: Split;
  starts_on: string; ends_on: string; expected_return: string; our_percent: string; notes: string; entity_id: string; account_id: string;
  owner_person_id: string; run_by_person_id: string; partners: PartnerDraft[];
}) {
  const body: Record<string, unknown> = {
    ownership: f.ownership, name: f.name.trim(), currency: f.currency.trim().toUpperCase(), holder: f.holder, profit_split: f.profit_split, loss_split: f.loss_split,
    partners: f.partners.map((p) => ({ ...(p.person_id ? { person_id: p.person_id } : { name: p.name.trim() }), ...(p.percent.trim() ? { percent: p.percent.trim() } : {}) })),
  };
  const optional: [string, string][] = [["what", f.what], ["starts_on", f.starts_on], ["ends_on", f.ends_on], ["expected_return", f.expected_return], ["our_percent", f.our_percent],
    ["notes", f.notes], ["entity_id", f.entity_id], ["account_id", f.account_id], ["owner_person_id", f.owner_person_id], ["run_by_person_id", f.run_by_person_id]];
  for (const [k, v] of optional) if (v.trim()) body[k] = v.trim();
  return body;
}

/** One line for a list row. */
export function dealMeta(d: Pick<DealRow, "ownership" | "mine" | "owner_name" | "run_by_name" | "holder_label" | "ends_on" | "put_in_total" | "currency" | "amounts_hidden">, date: (v: string) => string, mask: (v: string) => string = (v) => v): string {
  return [
    d.ownership === "private" ? "Private" : "Family",
    d.mine ? "Yours" : d.owner_name || (d.run_by_name ? `Run by ${d.run_by_name}` : null),
    d.amounts_hidden || d.put_in_total === undefined ? null : `${mask(amountText(d.put_in_total, d.currency))} put in`,
    d.ends_on ? `ends ${date(d.ends_on)}` : null,
  ].filter(Boolean).join(" · ");
}

/** What a money row says, in a line. */
export function moveLine(m: Pick<DealMove, "kind_label" | "amount" | "currency" | "partner_name" | "status" | "status_label" | "undone">): string {
  const parts = [m.kind_label, m.partner_name, m.amount === null ? "Hidden" : amountText(m.amount, m.currency)];
  if (m.status !== "recorded") parts.push(m.status_label);
  if (m.undone) parts.push("undone");
  return parts.filter(Boolean).join(" · ");
}

/** Where a partner stands, in words. */
export function partnerStatus(p: Pick<DealPartner, "ours" | "family" | "agreed" | "confirmed" | "dispute_note">, closing: boolean): { label: string; tone: "neutral" | "success" | "warning" | "danger" } | null {
  if (p.dispute_note) return { label: "Disputed", tone: "danger" };
  if (!p.ours && p.family && !p.agreed) return { label: "Asked", tone: "warning" };
  if (closing) return p.confirmed ? { label: "Confirmed", tone: "success" } : { label: "Waiting", tone: "warning" };
  return null;
}

/** The documents a deal has, as the proof choices for an outside partner. */
export function proofChoices(docs: { documents?: { document: { id: string; title: string } }[] } | null | undefined): { id: string; label: string }[] {
  return (docs?.documents || []).map((r) => ({ id: r.document.id, label: r.document.title }));
}

/** Totals "In deals" and "Held for partners": shown only when present and not empty. */
export type DealTotals = { in_deals?: { currency: string; amount: string }[]; held_for_partners?: { currency: string; amount: string }[] };
export function dealTotalRows(t: DealTotals | null | undefined): { key: "in_deals" | "held_for_partners"; label: string; rows: { currency: string; amount: string }[] }[] {
  const out: { key: "in_deals" | "held_for_partners"; label: string; rows: { currency: string; amount: string }[] }[] = [];
  for (const [key, label] of [["in_deals", "In deals"], ["held_for_partners", "Held for partners"]] as const) {
    const rows = (t?.[key] || []).filter((r) => Number(r.amount) !== 0);
    if (rows.length) out.push({ key, label, rows });
  }
  return out;
}
