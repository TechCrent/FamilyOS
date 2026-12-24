import { DEPARTMENTS } from "@/design/departments";

/** D01 approvals: shapes and wording shared by the queue and the request screen. */
export type QueueItem = { id: string; title: string; department: string; status: string; requester: string; created_at?: string };

/** The department that owns a rule, in words. D01 is the approval centre itself. */
export function owner(code: string) {
  return code === "D01" ? "Family decisions" : DEPARTMENTS[code]?.label || code;
}

/** Statuses where nothing is left to decide (the server is still the judge). */
export const SETTLED = ["draft", "approved", "rejected", "returned", "withdrawn", "expired", "closed", "emergency_approved"];

/** A9 inbox views. Drafts never wait on anyone. */
export type InboxView = "waiting" | "sent" | "approved" | "rejected" | "expired";
export const INBOX_VIEWS: { id: InboxView; label: string }[] = [
  { id: "waiting", label: "Waiting" }, { id: "sent", label: "Sent" }, { id: "approved", label: "Approved" },
  { id: "rejected", label: "Rejected" }, { id: "expired", label: "Expired" },
];
export type InboxRow = QueueItem & {
  status_label: string; updated_at: string; deadline_at?: string | null; is_emergency: boolean;
  role: "asked" | "decide" | "standing_in" | "watching" | "involved"; for?: string | null;
  conditions_open: number; review_due: boolean;
};
