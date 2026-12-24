import type { StatusTone } from "./format";

/** One row of the activity feed. */
export type ActivityItem = {
  id: string;
  department?: string | null;
  title: string;
  summary: string;
  occurred_at: string;
  actor?: string | null;
  actor_username?: string | null;
  /** Batch 15, G5: this event corrects or withdraws an earlier one. */
  correction?: "" | "corrected" | "withdrawn";
  corrects_id?: string | null;
  /** A later event corrected or withdrew this one. */
  corrected_later?: { id: string; kind: "corrected" | "withdrawn" } | null;
};

/** The tag a row shows: what this event did to an earlier one, or what happened to it later. */
export function correctionStatus(item: ActivityItem): { label: string; tone: StatusTone } | null {
  if (item.corrected_later) return { label: item.corrected_later.kind === "withdrawn" ? "Withdrawn later" : "Changed later", tone: "warning" };
  if (item.correction === "withdrawn") return { label: "Withdrawn", tone: "warning" };
  if (item.correction === "corrected") return { label: "Correction", tone: "info" };
  return null;
}

/** The other event a row links to, if any. */
export function linkedId(item: ActivityItem): string | null {
  return item.corrected_later?.id || item.corrects_id || null;
}
