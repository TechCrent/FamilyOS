/**
 * D05 property: shapes and rules. The server works out, per property, what this
 * person may do (`my_access`) and checks again on every action; these helpers
 * only decide which actions to offer.
 */

import type { PlaceFields } from "./place";

export type PropertyRow = PlaceFields & {
  id: string; public_id: string; name: string; property_type: string; status: string; status_label: string; ownership: string;
  review_status: string; city: string; country: string; owner: string | null; my_access: string[];
  can_review?: boolean; can_resubmit?: boolean; review_decisions?: string[]; i_own_it_alone?: boolean; decides_alone?: boolean;
};
export type Maintenance = {
  id: string; reference: string; category: string; category_label: string; description: string; priority: string; status: string;
  status_label: string; reported_by: string | null; estimated_cost?: string | null; approved_cost?: string | null; actual_cost?: string | null;
  approved_by?: string | null; contractor?: string; currency?: string; completion_note?: string;
  /** What the server would accept from this person now. Older servers don't send it. */
  allowed?: string[]; reported_by_me?: boolean;
  /** The building, floor or room it is in. */
  component?: string | null;
};
export type Tenancy = {
  id: string; tenant_name: string; rent_amount: string; currency: string; frequency: string; deposit_amount: string; starts_on: string;
  ends_on: string | null; status: string;
  statement: { due_to_date: string; paid_verified: string; awaiting_verification: string; arrears: string; credit: string };
  payments: { id: string; amount: string; paid_on: string; reference: string; kind: string; status: string; recorded_by: string | null; allowed?: string[]; verify_note?: string; in_finance?: boolean }[];
};
export type AccessGrant = { id: string; grantee: string; actions: string[]; purpose: string; expires_on: string | null; revoked: boolean; component_ids?: string[] };
export type Interest = {
  id: string; interest_label: string; holder_name: string; share_percentage: string | null; verification_status: string;
  verified_by: string | null; verification_basis: string; recorded_by: string | null;
};
export type Property = PropertyRow & {
  note: string; description?: string; address_line?: string; title_reference?: string; review_note?: string; proposed_by?: string;
  maintenance_limit?: string; currency?: string;
  /** Households living there, for "Someone moved out". Older servers don't send it. */
  households?: { id: string; name: string }[];
  components?: { id: string; name: string; component_type: string; parent?: string | null }[];
  /** This person was given some parts only, so nothing about the rest is sent. */
  parts_only?: boolean;
  /** Only for its owner: who else was given access. */
  grants?: AccessGrant[];
  interests?: Interest[];
  tenancies?: Tenancy[];
  maintenance?: Maintenance[];
};

export const PROPERTY_TYPES = ["residential", "commercial", "hotel", "office", "shop", "warehouse", "agricultural", "farm", "plantation", "land", "other"] as const;
export const OWNERSHIP = [
  { id: "collective", label: "The family" },
  { id: "individual", label: "Me (private)" },
  { id: "business", label: "A business" },
] as const;
export const INTERESTS = ["legal_ownership", "beneficial", "joint", "co_ownership", "family_collective", "business_entity", "leasehold", "trusteeship", "customary", "tenancy", "other"] as const;
export const PROBLEMS = ["plumbing", "electrical", "roofing", "structural", "painting", "locks", "water", "air_conditioning", "cleaning", "landscaping", "pest_control", "waste", "security", "fire_safety", "power", "general"] as const;
export const PRIORITIES = ["emergency", "urgent", "normal", "low"] as const;

/** Who owns it, in a member's words. */
export function ownershipWords(ownership: string) {
  return ownership === "collective" ? "Family property" : ownership === "individual" ? "Private" : ownership === "business" ? "Business property" : ownership;
}

/** Same rule as the console: the owner may do everything. */
export function canDo(p: Pick<PropertyRow, "my_access">, action: string) {
  return p.my_access.includes(action) || p.my_access.includes("owner");
}

export type WorkStep = "plan" | "approve" | "reject" | "start" | "complete" | "verify" | "not_fixed";
const STEP_ORDER: WorkStep[] = ["plan", "approve", "reject", "start", "complete", "verify", "not_fixed"];

/**
 * What someone may do next with a repair on the phone. The server sends the list (`allowed`) and checks again; a
 * server that doesn't send it only offers pricing, starting and completing, as before.
 */
export function workSteps(r: Pick<Maintenance, "status" | "allowed">, manager: boolean): WorkStep[] {
  if (r.allowed) return STEP_ORDER.filter((s) => r.allowed!.includes(s));
  if (!manager) return [];
  const out: WorkStep[] = [];
  if (["reported", "rejected"].includes(r.status)) out.push("plan");
  if (r.status === "approved") out.push("start");
  if (["approved", "in_progress"].includes(r.status)) out.push("complete");
  return out;
}

/** Accept or reject a rent payment: only when the server offers it. */
export function paymentSteps(pay: { allowed?: string[] }): ("accept" | "reject")[] {
  return (["accept", "reject"] as const).filter((a) => pay.allowed?.includes(a));
}

/** The decisions a reviewer may make on a registration now; while it waits for its sender, only to reject it. */
export function reviewDecisions(p: Pick<PropertyRow, "can_review" | "review_decisions">): ("approve" | "needs_information" | "reject")[] {
  if (!p.can_review) return [];
  const all = ["approve", "needs_information", "reject"] as const;
  return p.review_decisions ? all.filter((d) => p.review_decisions!.includes(d)) : [...all];
}

export type Job = {
  id: string; reference: string; category_label: string; description: string; priority: string; status: string; status_label: string;
  property: { name: string; address: string }; completion_note: string; allowed: string[];
};

/** A payment can be recorded only on a running tenancy. */
export function canRecordPayment(t: Pick<Tenancy, "status">, p: Pick<PropertyRow, "my_access">) {
  return canDo(p, "tenants") && ["active", "notice"].includes(t.status);
}

export function moneyProblem(value: string, required = true) {
  const v = value.trim();
  if (!v) return required ? "Write an amount." : null;
  return /^\d+(\.\d{1,2})?$/.test(v) ? null : "Write an amount like 250 or 99.50.";
}

export function shareProblem(value: string) {
  const v = value.trim();
  if (!v) return null;
  const n = Number(v);
  return /^\d+(\.\d{1,2})?$/.test(v) && n > 0 && n <= 100 ? null : "A share is a percentage from 0.01 to 100.";
}
