import { apiFetch } from "@/lib/api";
import { labelFor } from "@/lib/format";
import { getFamilyGroupId, getToken } from "@/lib/session";
import type { PlaceFields } from "@/lib/place";

export type Row = PlaceFields & {
  id: string; public_id: string; name: string; structure: string; structure_label: string; industry: string; status: string;
  registered_by?: string | null;
  status_label: string; review_status: string; my_access: string[];
  can_review?: boolean; can_resubmit?: boolean; review_decisions?: string[];
};
export type Interest = { id: string; kind_label: string; holder: string; share_percentage: string | null; voting_percentage: string | null;
  verification_status: string; verified_by: string | null; verification_basis: string; recorded_by: string | null; ended_on: string | null };
export type Change = { id: string; from: string | null; to: string; percentage: string; effective_on: string; reason: string; status: string;
  proposed_by: string | null; decided_by: string | null; decision_note: string };
export type Detail = Row & {
  note: string; description?: string; registration_number?: string; review_note?: string; proposed_by?: string; modules?: string[];
  units?: { id: string; kind: string; name: string }[];
  relationships?: { id: string; entity: string; kind_label: string; registration_number: string; ends_on: string | null }[];
  members?: { id: string; username: string; role: string; role_label: string; modules: string[]; expires_on: string | null; profession: string }[];
  interests?: Interest[]; changes?: Change[];
  appointments?: { id: string; role_label: string; who: string; starts_on: string; ends_on: string | null; basis: string; authority: string }[];
  licences?: { id: string; kind: string; name: string; authority: string; expires_on: string | null; state: string; renewed: boolean }[];
  events?: { at: string; by: string | null; action: string; to: string; note: string }[];
  commercial_notes?: boolean;
  commercial_note?: string;
  parties?: Party[];
  contracts?: Contract[];
  projects?: Project[];
};
export type Party = {
  id: string; name: string; kind: string; kind_label: string; contact_id: string | null; status: string; private_notes?: string;
};
export type Contract = {
  id: string; title: string; party_id: string | null; party_name: string | null; kind: string; kind_label: string; status: string;
  starts_on: string | null; ends_on: string | null; value_reference: string; document_id: string | null; owner: string | null;
  posted_to_finance: boolean;
};
export type Milestone = { id: string; name: string; due_on: string | null; status: string };
export type Project = {
  id: string; name: string; status: string; lead: string | null; starts_on: string | null; ends_on: string | null; members: string[];
  task_id: string | null; completion_note: string; cancel_reason: string; milestones: Milestone[];
  history: { at: string; by: string | null; action: string; note: string }[];
};
export type Act = (fn: () => Promise<unknown>, done?: string) => void;

export const label = (s: string) => labelFor(s);
export const ROLES = ["administrator", "finance_admin", "hr_admin", "operations_manager", "compliance_officer", "auditor", "reviewer", "staff", "professional", "owner"];
export const STATUSES = ["under_registration", "active", "suspended", "dormant", "restructuring", "under_acquisition", "under_liquidation", "dissolved", "sold", "historical", "archived"];
export const MODULES = ["registry", "ownership", "governance", "compliance", "documents", "finance", "people", "contracts", "projects"];
export function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}
export function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/businesses${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}
export const msg = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");