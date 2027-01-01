import type { Href } from "expo-router";
import { useApi } from "./useApi";

/** The assistant (Batch 11). The server says whether it can be used; until a provider is set up it's "Coming soon". */
export type AssistantStatus = {
  status: "coming_soon" | "blocked" | "off_for_family" | "off_for_you" | "paused_cap" | "available";
  label: string;
  detail: string;
  available: boolean;
  personal_enabled: boolean;
  /** "Let FamilyAI do things": off until the person turns it on. */
  actions_enabled?: boolean;
  /** Starting questions for the screen the person came from. */
  suggested?: string[];
};

export type AnswerPart = { kind: "fact" | "summary" | "guess" | "phone" | "online"; text: string; sources: string[] };
export type AnswerSource = { ref: string; type: string; id: string | null; title: string; available: boolean; url?: string; site?: string };
/** Opens an area, or one record the server has checked the person can still open. */
export type AnswerSuggestion = { label: string; area: string; record?: { type: string; id: string }; url?: string; go?: boolean };
/** A picture found online (stage 10), fetched through the server. */
export type AnswerPicture = { id: string; title: string; url: string; site: string; credit: string };
export type AssistantMessage = {
  id: string; role: "question" | "answer"; text: string; parts: AnswerPart[]; sources: AnswerSource[];
  suggestions: AnswerSuggestion[]; pictures?: AnswerPicture[]; checked?: string[]; cards?: ActionCard[]; tasks?: AssistantTask[]; created_at: string;
  /** A question offering the detailed breakdown, when the answer was a summary of more. */
  offer?: string;
};
/** One detail of a waiting card that can be corrected. `reload`: picking another changes what the `depends` ones offer. */
export type CardField = {
  name: string; label: string; kind: "text" | "long" | "number" | "date" | "time" | "moment" | "choice" | "many" | "lines";
  value: string | string[]; required: boolean; reload: boolean; depends: boolean; extra: boolean; money?: boolean; options: { id: string; label: string }[];
};
/** A card FamilyAI prepared. Nothing happens until the person taps Confirm (stage 2). */
export type ActionCard = {
  id: string; action: string; label: string; title: string; rows: [string, string][]; sensitive: boolean;
  /** Needed details still blank: it can't be confirmed until they're filled in. */
  missing?: string[];
  needs_approval: boolean; status: "waiting" | "done" | "sent_for_approval" | "cancelled" | "expired" | "failed";
  status_label: string; fingerprint: string; expires_at: string; conversation: string | null;
  /** A phone action, asked in the FamilyAI app: confirmed only there (stage 3F). */
  phone?: boolean;
  can_edit?: boolean;
  result: { type?: string; id?: string; label?: string; reason?: string; open?: { type: string; id: string; draft: string };
    area?: string };
};
/** A request that takes several steps (stage 4). Nothing runs until Start; each change still gets its own card. */
export type TaskStep = {
  n: number; text: string; status: "pending" | "running" | "waiting" | "done" | "skipped" | "failed";
  status_label: string; result: string; cards: ActionCard[];
};
export type AssistantTask = {
  id: string; goal: string; status: "planned" | "running" | "waiting" | "done" | "cancelled" | "stopped";
  status_label: string; can_start: boolean; can_cancel: boolean; stop_reason: string; steps: TaskStep[];
  current: number; cost_usd: string; limit_usd: string; phone: boolean; conversation: string | null;
  created_at: string; started_at: string | null; finished_at: string | null; events: { at: string; text: string }[];
};
export type ActivityItem =
  | { type: "task"; at: string; task: AssistantTask }
  | { type: "action"; at: string; action: ActionCard };
/** Stage 5: one thing FamilyAI remembers about the person. */
export type Memory = { id: string; text: string; kind: "preference" | "fact" | "routine" | "rule"; kind_label: string;
  origin: "said" | "inferred"; origin_label: string; updated_at: string };
export type MemoryOverview = { enabled: boolean; assistant_on: boolean; limit: number; count: number; memories: Memory[] };
export type Conversation = { id: string; title: string; updated_at: string; expires_at: string; messages: AssistantMessage[] };
export type ConversationSummary = { id: string; title: string; updated_at: string; expires_at: string };

export function useAssistantStatus(area?: string) {
  return useApi<AssistantStatus>(area ? `/assistant/status/?area=${encodeURIComponent(area)}` : "/assistant/status/");
}

/** Where a suggestion opens: always the normal screen, where the person does it themselves. */
export const AREA_ROUTES: Record<string, Href> = {
  home: "/home", documents: "/documents", calendar: "/calendar", tasks: "/tasks", finance: "/finance",
  contacts: "/contacts", households: "/households", education: "/education", properties: "/properties",
  messages: "/messages", workflows: "/workflows", approvals: "/approvals", family: "/family",
  businesses: "/businesses", directory: "/more", governance: "/more", analytics: "/more",
};

/** Suggestions only FamilyAI itself can carry out. Here they aren't offered, rather than opening Home. */
export const FAMILYAI_ONLY = new Set(["use_apps", "usage_later"]);

/** What "Tell me more" asks. */
export const TELL_MORE = "Yes, give me the full breakdown";
export const PART_LABEL: Record<AnswerPart["kind"], string> = {
  fact: "From your records",
  summary: "Summary",
  guess: "Not from your records",
  phone: "From your phone",
  online: "From the internet",
};
/** Stage 6: the daily briefing and reminders. */
export type ProactiveSettings = {
  available: boolean; timezone: string;
  briefing: { enabled: boolean; time: string; covers: string[]; summary: boolean };
  reminders: { enabled: boolean; scheduled: number };
  sections: { key: string; label: string }[];
};
export type BriefingItem = { text: string; type: string; id: string };
export type Briefing = { id: string; on: string; summary: string; created_at: string;
  sections: { key: string; title: string; empty: string; items: BriefingItem[] }[] };
/** One of the last 30 days' briefings, in the history. */
export type BriefingSummary = { id: string; on: string; summary: string; count: number };
/** What a briefing in the history says on its line. */
export const briefingLine = (b: BriefingSummary) => b.summary || (b.count ? `${b.count} ${b.count === 1 ? "thing" : "things"}` : "Nothing that day");
export type Reminder = { id: string; text: string; remind_at: string; status: "scheduled" | "sent" | "cancelled";
  place: string; /** The app whose phone rings at the time; "" when none does. */ ring: string; /** When it comes, in words. */ when: string;
  /** How it repeats; null when it comes once. `repeats` is the same in words ("Every day until 3 Mar 2027"), empty when once. */
  repeat: { frequency: "daily" | "weekly" | "monthly" | "yearly"; interval: number; weekdays: number[]; until: string | null } | null; repeats: string;
  /** A repeating one's coming times (up to 14, the first is `remind_at`), for planning alarms; empty otherwise. */ next_times?: string[] };
