import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";

import type { PlaceFields } from "@/lib/place";

export type Row = PlaceFields & {
  id: string; public_id: string; name: string; property_type: string; status: string; status_label: string; ownership: string;
  review_status: string; city: string; country: string; owner: string | null; my_access: string[];
  can_review?: boolean; can_resubmit?: boolean; review_decisions?: string[];
};
export type Maint = {
  id: string; reference: string; category: string; category_label: string; description: string; priority: string; status: string;
  status_label: string; reported_by: string | null; estimated_cost?: string | null; approved_cost?: string | null; actual_cost?: string | null;
  approved_by?: string | null; approval_level?: string; contractor?: string; manager?: string | null; currency?: string;
  needs_emergency_review?: boolean; completion_note?: string; history?: { action: string; by: string }[];
  /** What the server would accept from this person now. */
  allowed?: string[];
};
export type Tenancy = {
  id: string; tenant_name: string; rent_amount: string; currency: string; frequency: string; deposit_amount: string; starts_on: string;
  ends_on: string | null; status: string; operated?: boolean;
  statement: { due_to_date: string; paid_verified: string; awaiting_verification: string; arrears: string; credit: string };
  charges?: { id: string; due_on: string; amount: string; waived: boolean; status: string }[];
  payments: { id: string; amount: string; paid_on: string; reference: string; kind: string; status: string; recorded_by: string | null; allowed?: string[] }[];
};
export type Detail = Row & {
  note: string; description?: string; address_line?: string; title_reference?: string; review_note?: string; proposed_by?: string;
  locality?: string; district?: string; region?: string; parcel_reference?: string; condition?: string;
  maintenance_limit?: string; currency?: string;
  /** A higher upkeep limit waiting for another adult's yes. Older servers don't send it. */
  limit_request?: PlaceFields["request"];
  /** Households living there, for "Someone moved out". Older servers don't send it. */
  households?: { id: string; name: string }[];
  components?: { id: string; name: string; component_type: string; parent?: string | null }[];
  interests?: { id: string; interest_label: string; holder_name: string; share_percentage: string | null; verification_status: string;
    verified_by: string | null; verification_basis: string; recorded_by: string | null }[];
  encumbrances?: { id: string; kind_label: string; description: string; status: string; holder_name?: string; amount?: string | null; currency?: string; recorded_by?: string | null; review_note?: string }[];
  occupancies?: { id: string; category_label: string; occupant: string; occupant_person_id?: string | null; component_id?: string | null; starts_on: string; ends_on: string | null; component?: string | null }[];
  tenancies?: Tenancy[];
  maintenance?: Maint[];
  schedules?: { id: string; name: string; next_due: string; overdue: boolean; responsible: string | null; every_months?: number; category?: string; last_done?: string | null }[];
  grants?: { id: string; grantee: string; actions: string[]; purpose: string; expires_on: string | null; revoked: boolean; component_ids?: string[] }[];
  events?: { at: string; by: string | null; action: string; to: string; note: string }[];
  inspections?: { id: string; timing: string; purpose: string; findings: string; status: string; scheduled_on: string | null; contractor: string | null; completed_by: string | null }[];
  engagements?: { id: string; contractor_id: string; contractor: string; trade: string; status: string; scope: string; starts_on: string; ends_on: string | null }[];
  valuations?: { id: string; amount: string; currency: string; as_of: string; basis: string; valued_by: string; note: string }[];
  policies?: { id: string; provider_name: string; policy_reference: string; cover: string; starts_on: string; ends_on: string; premium_reference: string; last_reminded_on: string | null }[];
  utilities?: { id: string; kind: string; account_reference: string; provider_name: string; notes: string; readings: { id: string; read_on: string; value: string; unit: string }[] }[];
  farms?: { id: string; name: string; use: string }[];
  livestock?: { id: string; species: string; count: number; as_of: string; farm_unit: string | null; movements: { id: string; kind: string; quantity: number; reason: string; count_after: number }[] }[];
};

export function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}
export function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/properties${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}
export const msg = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");
export const CATEGORIES = ["plumbing", "electrical", "roofing", "structural", "painting", "locks", "water", "air_conditioning", "cleaning",
  "landscaping", "pest_control", "waste", "security", "fire_safety", "power", "general"];

export const PROPERTY_TYPES = ["residential", "commercial", "hotel", "office", "shop", "warehouse", "agricultural", "farm", "plantation", "land", "other"];
export const INTERESTS = ["legal_ownership", "beneficial", "joint", "co_ownership", "family_collective", "business_entity", "leasehold", "trusteeship", "customary", "tenancy", "other"];

export const LIFECYCLE = ["under_acquisition", "pending_verification", "active", "under_development", "under_construction", "occupied", "vacant",
  "partially_occupied", "under_maintenance", "disputed", "abandoned", "inactive", "transferred", "disposed", "archived"];
export const NEEDS_OWNER = ["transferred", "disposed", "archived"];
export const NEEDS_REASON = [...NEEDS_OWNER, "disputed", "abandoned"];
export const ENCUMBRANCE_KINDS: [string, string][] = [["mortgage", "Mortgage"], ["lien", "Lien"], ["caveat", "Caveat"], ["easement", "Easement or right of way"],
  ["boundary_claim", "Boundary claim"], ["customary_claim", "Customary claim"], ["restriction", "Restriction"], ["other", "Other"]];
export const OCCUPANCY_KINDS: [string, string][] = [["owner", "Owner-occupied"], ["family", "Family-occupied"], ["tenant", "Tenant-occupied"],
  ["caretaker", "Employee or caretaker"], ["third_party", "Authorised third party"], ["guest", "Guest or temporary"], ["unauthorised", "Disputed or unauthorised"]];
export const UPKEEP_KINDS = ["structural", "roofing", "plumbing", "electrical", "painting", "locks", "water", "air_conditioning", "cleaning", "landscaping", "pest_control", "waste"];

export const GROUPS = [
  { id: "record", label: "Record", has: ["record", "parts", "history"] },
  { id: "ownership", label: "Ownership", has: ["ownership", "encumbrances", "valuations", "insurance"] },
  { id: "occupancy", label: "Occupancy", has: ["occupancy", "tenancies"] },
  { id: "upkeep", label: "Upkeep", has: ["maintenance", "building", "upkeep", "inspections", "contractors", "utilities", "farm"] },
  { id: "money", label: "Money", has: ["money"] },
  { id: "access", label: "Access", has: ["access", "operators"] },
  { id: "documents", label: "Documents", has: ["documents"] },
];

export type Post = (path: string, body?: object) => Promise<Detail>;
export type Act = (fn: () => Promise<unknown>, done?: string) => void;
