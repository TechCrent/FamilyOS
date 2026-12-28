import type { AnswerPart, AnswerPicture, AnswerSource, AnswerSuggestion } from "@/components/AssistantAnswer";

/** One detail of a waiting card that can be corrected. `reload`: picking another changes what the `depends` ones offer. */
export type CardField = {
  name: string; label: string; kind: "text" | "long" | "number" | "date" | "time" | "moment" | "choice" | "many" | "lines";
  value: string | string[]; required: boolean; reload: boolean; depends: boolean; extra: boolean; money?: boolean; options: { id: string; label: string }[];
};
/** A card FamilyAI prepared. Nothing happens until the person clicks Confirm (ADR 0004). */
export type ActionCard = {
  id: string; action: string; label: string; title: string; rows: [string, string][]; sensitive: boolean; needs_approval: boolean;
  /** Needed details still blank: it can't be confirmed until they're filled in. */
  missing?: string[];
  status: "waiting" | "done" | "sent_for_approval" | "cancelled" | "expired" | "failed";
  status_label: string; fingerprint: string; expires_at: string; conversation: string | null; can_edit?: boolean;
  result: { type?: string; id?: string; label?: string; reason?: string; area?: string; next?: string; open?: { type: string; id: string; draft: string } };
};
/** A request that takes several steps. Nothing runs until Start; each change still gets its own card. */
export type AssistantTask = {
  id: string; goal: string; status: "planned" | "running" | "waiting" | "done" | "cancelled" | "stopped"; status_label: string;
  can_start: boolean; can_cancel: boolean; stop_reason: string;
  steps: { n: number; text: string; status: string; status_label: string; result: string; cards: ActionCard[] }[];
};
/** One long question worked on in the background. */
export type Job = {
  id: string; conversation: string; question: string; minutes: number; note: string; reason: string; seen: boolean;
  status: "offered" | "running" | "done" | "cancelled" | "stopped";
};
export type Message = {
  id: string; role: "question" | "answer"; text: string; parts: AnswerPart[]; sources: AnswerSource[];
  suggestions: AnswerSuggestion[]; pictures?: AnswerPicture[]; checked?: string[]; offer?: string;
  cards?: ActionCard[]; tasks?: AssistantTask[]; job?: Job | null;
};
export type Conversation = { id: string; title: string; updated_at: string; messages: Message[] };
export type ActivityItem = { type: "task"; at: string; task: AssistantTask } | { type: "action"; at: string; action: ActionCard };
export type Kept = { id: string; question: string; remind_at: string };
