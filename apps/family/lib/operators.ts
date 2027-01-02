/** A business that runs a property, or part of one, for its owner. The server says which side someone is on and what they may do. */

export type OperatorKind = "owned" | "lease" | "management";
export type RentPaid = {
  id: string; amount: string; paid_on: string; status: string; status_label: string; note: string; from_the_business: boolean;
  /** Only for the business: where its own record stands. */
  my_record?: "counted" | "waiting" | "taken_back"; can_undo?: boolean;
};
export type OperatorRent = {
  currency: string; amount: string; frequency: string; charges: { id: string; due_on: string; amount: string; paid_by_a_payment: boolean }[]; payments: RentPaid[];
  statement: { due_to_date: string; paid_verified: string; arrears: string; awaiting_verification: string };
};
export type Operator = {
  id: string; status: "offered" | "active" | "ended" | "declined" | "withdrawn"; status_label: string; kind: OperatorKind; kind_label: string; side: "owner" | "operator" | "both" | "";
  property: { id: string; name: string }; currency: string; part: { id: string; name: string } | null; business: { id: string | null; name: string; private: boolean };
  starts_on: string; ends_on: string | null; running_now: boolean; repair_limit: string; rent_amount: string | null; rent_frequency: string; notes: string; end_reason: string;
  can: { accept: boolean; decline: boolean; withdraw: boolean; end: boolean; change: boolean; pay_rent: boolean }; rent?: OperatorRent | null;
};
export type OperatorList = {
  agreements: Operator[]; can: { offer: boolean }; businesses?: { id: string; name: string; same_owner: boolean }[];
  kinds?: { value: OperatorKind; label: string }[]; frequencies?: { value: string; label: string }[];
};
export type RentAccounts = { accounts: { id: string; name: string; currency: string }[]; charges?: OperatorRent["charges"] };

/** "Leased · First floor · from 1 Jan 2027". */
export function operatorMeta(a: Operator, format: (d: string) => string, forBusiness: boolean): string {
  return [a.kind_label, a.part?.name || (forBusiness ? null : "The whole property"), `from ${format(a.starts_on)}`, a.ends_on ? `to ${format(a.ends_on)}` : null].filter(Boolean).join(" · ");
}

/** Waiting offers first, then what runs now, then the past. */
export function sortOperators(rows: Operator[]): Operator[] {
  const at = (a: Operator) => (a.status === "offered" ? 0 : a.status === "active" ? 1 : 2);
  return [...rows].sort((a, b) => at(a) - at(b) || b.starts_on.localeCompare(a.starts_on));
}

export type OfferForm = { business: string; part: string; kind: OperatorKind; starts: string; ends: string; limit: string; rent: string; frequency: string; notes: string };
const MONEY = /^\d+(\.\d{1,2})?$/;

export function offerProblem(f: OfferForm): string | null {
  if (!f.business) return "Choose the business.";
  if (!f.starts) return "Choose when it starts.";
  if (f.ends && f.ends < f.starts) return "It can't end before it starts.";
  if (f.limit.trim() && !MONEY.test(f.limit.trim())) return "Enter the repair limit as an amount, such as 500.";
  if (f.kind === "lease" && f.rent.trim() && (!MONEY.test(f.rent.trim()) || Number(f.rent) <= 0)) return "Enter the rent as an amount above zero.";
  return null;
}

export function offerPayload(f: OfferForm) {
  const rent = f.kind === "lease" && f.rent.trim();
  return {
    business_id: f.business, component_id: f.part || null, kind: f.kind, starts_on: f.starts, ends_on: f.ends || null, repair_limit: f.limit.trim() || "0", notes: f.notes.trim(),
    ...(rent ? { rent_amount: f.rent.trim(), rent_frequency: f.frequency } : {}),
  };
}

/** "Same owner" is only offered for a business that has the same owner. */
export function kindsFor(list: OperatorList, businessId: string) {
  const same = Boolean(list.businesses?.find((b) => b.id === businessId)?.same_owner);
  return (list.kinds || []).filter((k) => k.value !== "owned" || same);
}

export const KIND_LINES: Record<OperatorKind, string> = {
  owned: "The property and the business have the same owner. No rent.",
  lease: "The business uses it and keeps what it earns. It can pay rent.",
  management: "The business looks after it for the owner.",
};

/** Colour and sign for one rent payment: money out for the business once its record counts, money in for the owner once accepted. */
export function rentTone(p: RentPaid, side: Operator["side"]): "in" | "out" | "move" {
  if (side === "operator") return p.my_record === "counted" ? "out" : "move";
  return p.status === "verified" ? "in" : "move";
}

export function rentState(p: RentPaid, side: Operator["side"]): string {
  if (side === "operator" && p.my_record === "taken_back") return "Taken back";
  if (side === "operator" && p.my_record === "waiting") return "Waiting for the account's keeper";
  return p.status === "recorded" ? "Waiting for the owner's side" : p.status === "verified" ? "Accepted" : "Not accepted";
}

export const openCharges = (r: Pick<OperatorRent, "charges">) => r.charges.filter((c) => !c.paid_by_a_payment);
