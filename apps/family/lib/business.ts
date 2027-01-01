/**
 * D06 business: shapes and rules. Each business is its own workspace; the server
 * says what this person may read and edit (`my_access` tokens such as
 * "read:projects" and "edit:contracts") and checks again on every action.
 */

import type { PlaceFields } from "./place";

export type BusinessRow = PlaceFields & {
  id: string; public_id: string; name: string; structure: string; structure_label: string; industry: string; status: string;
  status_label: string; review_status: string; my_access: string[];
  can_review?: boolean; can_resubmit?: boolean; review_decisions?: string[];
};
export type BusinessInterest = {
  id: string; kind_label: string; holder: string; share_percentage: string | null; voting_percentage: string | null;
  verification_status: string; verified_by: string | null; verification_basis: string; recorded_by: string | null; ended_on: string | null;
};
export type Contract = {
  id: string; title: string; party_id: string | null; party_name: string | null; kind: string; kind_label: string; status: string;
  starts_on: string | null; ends_on: string | null; value_reference: string; owner: string | null; posted_to_finance: boolean;
};
export type Milestone = { id: string; name: string; due_on: string | null; status: string };
export type Project = {
  id: string; name: string; status: string; lead: string | null; starts_on: string | null; ends_on: string | null; members: string[];
  completion_note: string; cancel_reason: string; milestones: Milestone[];
};
export type Business = BusinessRow & {
  note: string; description?: string; registration_number?: string; review_note?: string; proposed_by?: string; modules?: string[];
  members?: { id: string; username: string; role: string; role_label: string; modules: string[]; expires_on: string | null; profession: string }[];
  interests?: BusinessInterest[];
  appointments?: { id: string; role_label: string; who: string; starts_on: string; ends_on: string | null; basis: string; authority: string }[];
  licences?: { id: string; kind: string; name: string; authority: string; expires_on: string | null; state: string; renewed: boolean }[];
  commercial_note?: string;
  contracts?: Contract[];
  projects?: Project[];
};

export const STRUCTURES = ["sole_proprietorship", "partnership", "llc", "private_company", "public_company", "joint_venture", "cooperative", "trust", "informal", "unincorporated", "other"] as const;

export function has(b: Pick<BusinessRow, "my_access">, token: string) {
  return b.my_access.includes(token);
}

/** How this person stands in the business, in words. */
/** Only a private one has an owner; running a family one is managing it. An older server doesn't say which it is. */
export function standingWords(b: Pick<BusinessRow, "my_access" | "mine" | "ownership_choice">) {
  if (has(b, "owner")) return b.mine || b.ownership_choice === undefined ? "You own it" : "You manage it";
  if (has(b, "manage")) return "You manage it";
  if (b.my_access.some((t) => t.startsWith("read:"))) return "You work in it";
  return null;
}

export type ContractAction = "end" | "dispute";

export function contractActions(c: Pick<Contract, "status">, b: Pick<BusinessRow, "my_access">): ContractAction[] {
  if (!has(b, "edit:contracts") || c.status === "ended") return [];
  return c.status === "disputed" ? ["end"] : ["end", "dispute"];
}

export function projectLive(p: Pick<Project, "status">) {
  return !["completed", "cancelled"].includes(p.status);
}

/** Adding a milestone needs edit rights on projects and a project still running. */
export function canAddMilestone(p: Pick<Project, "status">, b: Pick<BusinessRow, "my_access">) {
  return has(b, "edit:projects") && projectLive(p);
}

/** An open milestone can be marked done by someone who may edit projects (same rule as the console). */
export function canFinishMilestone(m: Pick<Milestone, "status">, b: Pick<BusinessRow, "my_access">) {
  return has(b, "edit:projects") && m.status === "open";
}

export function percentProblem(value: string) {
  const v = value.trim();
  if (!v) return null;
  const n = Number(v);
  return /^\d+(\.\d{1,2})?$/.test(v) && n >= 0 && n <= 100 ? null : "A share is a percentage from 0 to 100.";
}

/** The decisions a reviewer may make on a registration now; while it waits for its sender, only to reject it. Older servers
 *  don't send the list, so the access token decides as before. */
export function reviewDecisions(b: Pick<BusinessRow, "my_access" | "review_status" | "can_review" | "review_decisions">): ("approve" | "needs_information" | "reject")[] {
  const may = b.can_review ?? (b.my_access.includes("review") && ["pending", "needs_information"].includes(b.review_status));
  if (!may) return [];
  const all = ["approve", "needs_information", "reject"] as const;
  return b.review_decisions ? all.filter((d) => b.review_decisions!.includes(d)) : [...all];
}
