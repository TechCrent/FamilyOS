export type Institution = {
  id: string;
  name: string;
  kind: string;
  country: string;
  city?: string;
  website?: string;
  accreditation?: string;
  notes?: string;
};

export type Enrolment = {
  id: string;
  institution: { id: string; name: string };
  programme_name: string;
  status: string;
  level?: string;
  study_mode?: string;
  starts_on?: string | null;
  expected_completion?: string | null;
  completed_on?: string | null;
  admitted_on?: string | null;
  award?: string;
  verification: string;
  verified_by?: string | null;
  verification_note?: string;
  notes?: string;
};

export type Profile = {
  person_id: string;
  name: string;
  visible_sections: string[];
  full: boolean;
  can_edit: boolean;
  current_status?: string;
  learning_interests?: string;
  family_visible_sections?: string[];
  shares?: { id: string; username: string; sections: string[]; expires_at?: string | null }[];
  enrolments: Enrolment[];
};

export type Person = { person_id: string; name: string; sections: string[]; full: boolean };

export type ResultItem = {
  id: string;
  kind?: string;
  title?: string;
  taken_on?: string | null;
  score?: string | null;
  max_score?: string | null;
  grade?: string;
  weight?: string | null;
  verification?: string;
};

export type EduRecord = {
  id: string;
  kind?: string;
  title?: string;
  status?: string;
  verification: string;
  source?: string;
  created_by?: string;
  has_document?: boolean;
  note?: string;
  expired?: boolean;
  period?: string;
  credits?: string;
  final_mark?: string;
  final_grade?: string;
  institution_name?: string;
  programme_name?: string;
  achieved_on?: string | null;
  expires_on?: string | null;
  results?: ResultItem[];
  milestones?: { title: string; done: boolean }[];
};

export type Kind = "course" | "qualification" | "application" | "funding_application" | "skill" | "goal" | "project" | "achievement";

export type Records = {
  can_edit: boolean;
  sections: "all" | string[];
  course?: EduRecord[];
  qualification?: EduRecord[];
  application?: EduRecord[];
  funding_application?: EduRecord[];
  skill?: EduRecord[];
  goal?: EduRecord[];
  project?: EduRecord[];
  achievement?: EduRecord[];
  calculations?: {
    grading_system?: string;
    grading_version?: number;
    periods?: { period: string; average: string; gpa?: string }[];
    cumulative_average?: string;
    cumulative_gpa?: string;
    credits_earned?: string;
    includes_unverified?: boolean;
    note?: string;
  };
  mentorships?: unknown[];
};

export type Opportunity = {
  id: string;
  name: string;
  sponsor?: string;
  kind: string;
  deadline?: string | null;
  eligibility?: string;
  coverage?: string;
  source_url?: string;
  verification: string;
  added_by?: string;
  open?: boolean;
};

export type Programme = {
  id: string;
  title: string;
  kind: string;
  status: string;
  description?: string;
  participant_count?: number;
  is_organiser?: boolean;
  sessions?: { id: string; title: string; on?: string | null }[];
  me?: { attended?: string[]; completed?: boolean; certificate_issued_on?: string | null; feedback?: string } | null;
};

export type Mentorship = {
  id: string;
  mentor: string;
  mentee: string;
  purpose: string;
  status: string;
  frequency?: string;
  review_on?: string | null;
  awaiting?: string[];
  my_role?: string[];
  notes?: { by: string; at: string; text: string; private?: boolean }[];
};

export type Family = {
  options: Record<string, string[]>;
  can: { verify: boolean; programmes: boolean; coordinate: boolean; administer: boolean };
  grading_systems?: { id: string; name: string; version: number; current?: boolean }[];
  opportunities: Opportunity[];
  programmes: Programme[];
  mentorships: Mentorship[];
  resources?: unknown[];
  assistance?: Assistance[];
};

export type Assistance = {
  id: string; person: string; category: string; description: string; status: string;
  finance_reference: string; arrangement?: string; can_coordinate: boolean;
};

export const SECTIONS: { id: string; label: string }[] = [
  { id: "current_study", label: "Where and what I study now" },
  { id: "history", label: "My full education history" },
  { id: "qualifications", label: "What I've completed" },
  { id: "results", label: "My courses and results" },
  { id: "applications", label: "My applications" },
  { id: "skills", label: "My skills" },
  { id: "goals", label: "My learning goals" },
  { id: "projects", label: "My research and projects" },
  { id: "achievements", label: "Achievements in my family portfolio" },
];

export const CURRENT_STATUSES = ["not_stated", "preschool", "school", "tertiary", "vocational", "professional", "working_and_studying", "not_in_education"];
export const START_STATUSES = ["planned", "application_preparing", "application_submitted", "admitted", "enrolled", "active"];

export const NEXT: Record<string, string[]> = {
  planned: ["application_preparing", "application_submitted", "enrolled", "withdrawn"],
  application_preparing: ["application_submitted", "withdrawn"],
  application_submitted: ["awaiting_admission", "admitted", "withdrawn"],
  awaiting_admission: ["admitted", "withdrawn"],
  admitted: ["enrolled", "deferred", "withdrawn"],
  enrolled: ["active", "deferred", "withdrawn"],
  active: ["deferred", "suspended", "withdrawn", "completed", "terminated"],
  deferred: ["enrolled", "active", "withdrawn"],
  suspended: ["active", "withdrawn", "terminated"],
  completed: ["graduated"],
};

export const KINDS: { id: Kind; label: string }[] = [
  { id: "course", label: "Courses and results" },
  { id: "qualification", label: "Qualifications" },
  { id: "application", label: "Applications" },
  { id: "funding_application", label: "Funding applications" },
  { id: "skill", label: "Skills" },
  { id: "goal", label: "Learning goals" },
  { id: "project", label: "Research and projects" },
  { id: "achievement", label: "Achievements" },
];

export function sectionLabel(key: string) {
  const found = SECTIONS.find((s) => s.id === key);
  if (found) return found.label;
  return key.replaceAll("_", " ").replace(/^\w/, (c) => c.toUpperCase());
}

export function kindLabel(kind: string) {
  return KINDS.find((k) => k.id === kind)?.label || sectionLabel(kind);
}

export function nextStatuses(status: string) {
  return NEXT[status] || [];
}

export function statusNeeds(status: string): "reason" | "date" | null {
  if (["withdrawn", "terminated", "suspended"].includes(status)) return "reason";
  if (["completed", "admitted", "enrolled"].includes(status)) return "date";
  return null;
}

export function verificationWord(value: string) {
  if (value === "verified") return "Verified";
  if (value === "documented") return "Documented";
  return "Self-reported";
}

export function verificationTone(value: string): "success" | "neutral" | "warning" {
  if (value === "verified") return "success";
  if (value === "documented") return "neutral";
  return "warning";
}

export function recordMeta(r: EduRecord) {
  return [
    r.period || null,
    r.credits ? `${r.credits} credits` : null,
    r.institution_name || null,
    r.achieved_on ? `on ${r.achieved_on}` : null,
    r.status ? sectionLabel(r.status) : null,
  ].filter(Boolean).join(" · ");
}

export function scoreProblem(value: string) {
  if (!value.trim()) return "Write a score.";
  return /^\d+(\.\d{1,2})?$/.test(value.trim()) ? null : "Write a number, like 70 or 18.5.";
}

export function joined(p: Pick<Programme, "me">) {
  return Boolean(p.me);
}

export function mentoringActions(m: Pick<Mentorship, "status" | "my_role" | "notes">) {
  const role = m.my_role || [];
  return {
    respond: m.status === "proposed" && role.some((r) => ["mentor", "mentee", "guardian"].includes(r)),
    note: m.status === "active" && m.notes !== undefined && role.some((r) => ["mentor", "mentee"].includes(r)),
  };
}
