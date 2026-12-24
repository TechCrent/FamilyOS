/** D15 welfare: shapes and wording. Cases are private; the server decides who sees what. */

export type IncidentRow = {
  id: string;
  reference: string;
  kind: string;
  priority: string;
  status: string;
  immediate_danger: boolean;
  created_at: string;
  reporter: string;
  coordinator: string | null;
  acknowledged_by: string | null;
  escalated: boolean;
  affected: { id: string; name: string }[];
  case: string | null;
  can_coordinate: boolean;
  can_acknowledge: boolean;
};

export type Incident = IncidentRow & {
  description: string;
  location: string;
  action_taken: string;
  help_needed: string;
  resolution: string;
  responders: { username: string; role: string; task_id: string | null }[];
  updates: { at: string; by: string; kind: string; text: string }[];
};

export type Case = {
  id: string;
  reference: string;
  category: string;
  status: string;
  urgency: string;
  confidential: boolean;
  owner: string | null;
  my_access: "metadata" | "general" | "full";
  summary?: string;
  beneficiary?: string;
  reported_by?: string;
  details?: string;
  immediate_needs?: string;
  requested_assistance?: string;
  outcome?: string;
  notes?: { id: string; author: string; text: string; internal: boolean; at: string }[];
  // Officer powers, as the server decides them.
  can_manage?: boolean;
  can_assign?: boolean;
  can_decide?: boolean;
  via_emergency_access?: boolean;
};

export type CaseAssistance = {
  id: string; kind: string; description: string; amount: string | null; currency: string; status: string;
  requested_by: string; approved_by: string | null; decision_reason: string;
  can_decide: boolean; can_review: boolean; can_manage: boolean; is_beneficiary: boolean;
};

// What a case manager can move a case to next (mirrors the console; the server enforces the real rules).
export const CASE_NEXT: Record<string, string[]> = {
  submitted: ["awaiting_review", "under_assessment", "declined"],
  awaiting_review: ["under_assessment", "awaiting_information", "declined"],
  under_assessment: ["awaiting_information", "eligible", "ineligible"],
  awaiting_information: ["under_assessment", "declined"],
  eligible: ["awaiting_approval", "under_review"],
  awaiting_approval: ["approved", "declined", "under_review"],
  approved: ["assistance_in_progress", "under_review"],
  assistance_in_progress: ["awaiting_follow_up", "resolved", "under_review"],
  awaiting_follow_up: ["assistance_in_progress", "resolved", "under_review"],
  under_review: ["under_assessment", "eligible", "ineligible", "awaiting_approval", "assistance_in_progress", "resolved", "declined"],
  resolved: ["reopened"],
  declined: ["reopened", "under_review"],
  withdrawn: ["reopened"],
  ineligible: ["reopened", "under_review"],
  reopened: ["awaiting_review", "under_assessment", "assistance_in_progress"],
};
export const CASE_NEEDS_REASON = ["declined", "ineligible", "reopened", "under_review"];
export const ASSIST_NEXT: Record<string, string> = { approved: "prepared", prepared: "dispatched", dispatched: "delivered", delivered: "confirmed" };

export type EmergencyContact = {
  id: string;
  name: string;
  username: string | null;
  relationship: string;
  phone: string;
  email: string;
  purpose: string;
  may_receive_information: boolean;
  may_make_decisions: boolean;
  consent_given: boolean;
};

export const KINDS = ["medical", "accident", "fire", "flood", "missing_person", "safety", "housing", "death", "other"] as const;
export const PRIORITIES = ["critical", "high", "elevated", "normal", "low", "info"] as const;
export const URGENCY = ["routine", "soon", "urgent", "emergency"] as const;
export const PURPOSES = ["primary", "secondary", "medical", "caregiver", "trusted", "local"] as const;
export const OPEN = ["reported", "acknowledged", "responding", "stabilised", "recovery"];

export function priorityTone(priority: string): "danger" | "warning" | "neutral" {
  if (priority === "critical" || priority === "high") return "danger";
  if (priority === "elevated") return "warning";
  return "neutral";
}

/** Someone reporting for another person must say who and why (the console's rule too). */
export function supportRequestProblem(forSelf: boolean, who: string, why: string, summary: string, categoryId: string) {
  if (!categoryId) return "Choose the kind of need.";
  if (!summary.trim()) return "Write a short summary.";
  if (!forSelf && (!who.trim() || !why.trim())) return "Say who it is for and why you are raising it for them.";
  return null;
}

/** An emergency contact needs at least one way to reach them. */
export function contactProblem(name: string, phone: string, email: string, username: string) {
  if (!name.trim()) return "Write their name.";
  // The phone form has no username field, so the message names only what it asks for.
  if (!(phone.trim() || email.trim() || username.trim())) return username === "" ? "Give a phone number or an email." : "Give a phone number, an email or their username.";
  return null;
}
