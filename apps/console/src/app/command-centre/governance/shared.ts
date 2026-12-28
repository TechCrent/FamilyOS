import { api, apiPost } from "@/lib/useApi";

export type Lite = { id: string; name: string };
export type OfficeLite = { id: string; title: string };

export type BodyMember = { id: string; person_id?: string; name: string; role: string; ends_on: string | null };
export type Body = {
  id: string;
  name: string;
  kind: string;
  purpose: string;
  jurisdiction: string;
  visibility: string;
  status: string;
  parent_id: string | null;
  members?: BodyMember[];
};
export type Holder = { id: string; name: string; kind: string; status: string; current: boolean; ends_on: string | null };
export type Office = {
  id: string;
  title: string;
  body_id: string | null;
  selection_method: string;
  term_months: number | null;
  seats: number;
  delegable_powers: string[];
  holders: Holder[];
};
export type Version = {
  id: string;
  number: number;
  status: string;
  text: string;
  change_summary: string;
  effective_from: string | null;
  approval_reference: string;
  author: string;
};
export type Instrument = {
  id: string;
  kind: string;
  title: string;
  status: string;
  current_version: Version | null;
  versions?: Version[];
};
export type Perms = { administer: boolean; approve_instruments: boolean };
export type Authority = {
  offices: { office_id: string; title: string; kind: string; ends_on: string | null }[];
  delegated_powers: { title: string; powers: string[] }[];
};

export type Result = {
  eligible: number; participating: number; for: number; against: number; abstain: number; valid_votes: number; did_not_vote: number;
  quorum_needed: number; quorum_met: boolean; tied?: boolean; weighted?: boolean; note: string;
};
export type Voter = { person_id: string; person: string; weight: number | null };
export type Dispute = { id: string; status: string; status_label: string; reason: string; raised_by: string; review_reason: string; can_review: boolean; note: string };
export type Proposal = {
  id: string; reference: string; body: Lite; title: string; purpose: string; proposed_action: string; proposer: string; proposer_name?: string;
  status: string; status_label: string; method_label: string; quorum_percent: number; secret_ballot: boolean; closes_at: string | null;
  electorate_size: number; votes_cast: number; result: Result | Record<string, never>; can_vote: boolean; i_voted: boolean; my_choice: string | null;
  can_run: boolean; is_proposer: boolean; conflicts: { person: string; nature: string; recused: boolean }[];
  votes?: { person: string; choice: string; proxy?: boolean }[];
  resolution: { id: string; reference: string; effective_on: string; responsible: string | null; implementation: string; task_id: string | null } | null;
  weighted: boolean; voters: Voter[]; can_appoint_proxy: boolean;
  my_proxy: { person_id: string; person: string; starts_at: string; ends_at: string } | null;
  proxy_for: { person_id: string; person: string }[]; outcome_disputed: boolean; settled: boolean; can_dispute: boolean; disputes: Dispute[];
};
export type Meeting = {
  id: string; body: Lite; title: string; kind: string; starts_at: string; location: string; agenda: string[]; status: string; confidential: boolean;
  minutes: string; minutes_status: string; minutes_approved_by: string | null; minutes_history: { at: string; by: string | null; note: string }[];
  attendance: { person_id: string; person: string; status: string }[]; members: { person_id: string; person: string; role: string }[];
  quorum: { voting_members: number; voting_present: number; needed: number; quorate: boolean }; can_run: boolean;
  whole_family?: boolean; can_edit?: boolean;
};
export type Election = {
  id: string; office: { id: string; title: string; seats: number }; electorate_body: string; status: string; method: string; secret_ballot: boolean; closes_at: string | null;
  candidates: { id: string; person: string; accepted: boolean | null; statement: string; is_me: boolean }[]; can_vote: boolean; i_voted: boolean;
  eligible: number; votes_cast: number;
  result: { counts?: { candidate: string; votes: number }[]; winners?: string[]; tie?: boolean; exhausted?: number; note?: string; status?: string };
  is_admin: boolean; outcome_disputed: boolean; settled: boolean; can_dispute: boolean; disputes: Dispute[]; free_seats?: number;
};
export type Plan = {
  id: string; office: { id: string; title: string }; basis: string; text: string; status: string; status_label: string;
  successors: { position: number; person_id: string; person: string }[]; note: string;
};
export type Incapacity = {
  id: string; office: { id: string; title: string }; person: string; kind_label: string; noted_on: string; note: string; recorded_by: string;
};

export const BODY_KINDS = [
  "family_council", "family_assembly", "branch_council", "household_committee", "committee",
  "advisory_board", "elders_council", "administrative_office", "task_group", "other",
];
export const BODY_ROLES = ["chair", "deputy", "secretary", "voting_member", "non_voting_member", "adviser", "observer"];
export const SELECTION = ["election", "appointment", "nomination_approval", "council_selection", "rotation", "succession", "custom"];
export const INSTRUMENT_KINDS = [
  "constitution", "charter", "bylaws", "policy", "code_of_conduct", "leadership_framework", "election_rules",
  "membership_rules", "dispute_procedure", "succession_policy", "terms_of_reference", "delegation_instrument",
  "special_resolution", "directive",
];
export const DECISION_RULES = [
  { value: "simple_majority", label: "Simple majority" },
  { value: "absolute_majority", label: "Absolute majority" },
  { value: "two_thirds", label: "Two-thirds" },
  { value: "unanimous", label: "Unanimous" },
  { value: "consensus", label: "Consensus" },
];
export const INCAPACITY_KINDS = [
  { value: "temporary_absence", label: "Temporary absence" },
  { value: "specific_duty", label: "Unable to perform a specific responsibility" },
  { value: "prolonged", label: "Prolonged incapacity, as recorded by the family" },
  { value: "legally_established", label: "Legally established incapacity, as recorded" },
];
export const ATTENDANCE = [
  { value: "present", label: "Present" },
  { value: "remote", label: "Joined remotely" },
  { value: "apologies", label: "Apologies" },
  { value: "absent", label: "Absent" },
];

export function gov<T>(path: string) {
  return api<T>(`/governance${path}`);
}

export function govPost<T = unknown>(path: string, body: unknown) {
  return apiPost<T>(`/governance${path}`, body);
}

/** A datetime-local value N days from now, to the minute, in local time. */
export function localStamp(offsetDays = 0, offsetMs = 0) {
  const date = new Date(Date.now() + offsetDays * 86_400_000 + offsetMs);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/** An ISO moment → the datetime-local value to show in a form. */
export function toLocalStamp(iso: string) {
  const date = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/** datetime-local value → ISO string the API expects. */
export function toIso(local: string) {
  return new Date(local).toISOString();
}

/** Run an action, then show what happened and reload. Errors stay visible next to the work. */
export type Runner = (fn: () => Promise<unknown>, done?: string) => Promise<void>;
