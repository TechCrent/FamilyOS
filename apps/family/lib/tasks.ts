/** D09 tasks: shapes, status groups and the actions a person may take. Mirrors the console; the server decides in the end. */

export type Task = {
  id: string;
  title: string;
  kind: string;
  status: string;
  priority: string;
  due_date: string | null;
  due_time?: string | null;
  owner_type: string;
  assignee: string | null;
  /** Everyone it's for: any one of them can do it. The first is `assignee`. */
  assignees?: string[];
  household?: { id: string; name: string } | null;
  /** Household work for someone who can't open the app: whoever has the task passes it on. */
  for_name?: string | null;
  created_by: string;
  requires_verification: boolean;
  category: { id: string; name: string } | null;
  can_manage: boolean;
  is_mine: boolean;
  overdue: boolean;
  parent_id: string | null;
  /** How far its subtasks have got; an older server doesn't say. */
  subtasks_done?: number;
  subtasks_total?: number;
  project: { id: string; name: string } | null;
};

/** One set of colours for tasks, as in "For you" (dashboards/home.py): red when late, gray until accepted, yellow until finished, then green. */
export function taskTone(task: { status: string; overdue?: boolean }): "danger" | "neutral" | "warning" | "success" {
  if (["completed", "verified"].includes(task.status)) return "success";
  if (task.overdue) return "danger";
  return ["accepted", "in_progress", "on_hold", "blocked", "under_review"].includes(task.status) ? "warning" : "neutral";
}

/** A household this person can make tasks for, and who in it can be given one. */
export type HouseholdChoice = { id: string; name: string; people: { member_id: string | null; username: string | null; name: string; staff: boolean; can_open: boolean }[] };

export type Participant = { id: string; username: string; role: string; response: string; response_reason: string; is_me: boolean };

export type TaskDetail = {
  id: string;
  title: string;
  status: string;
  assignee: string | null;
  assignees?: string[];
  household?: { id: string; name: string } | null;
  for_name?: string | null;
  /** Who finished it. */
  completed_by?: string | null;
  due_time?: string | null;
  due_date: string | null;
  overdue: boolean;
  /** Minutes before, for one with a due time; whole days before for one with only a date. */
  reminder_minutes: number[];
  reminder_days: number[];
  /** This person's phone rings when it's due. */
  rings: boolean;
  can_manage: boolean;
  is_mine: boolean;
  requires_verification: boolean;
  accountable: string[];
  participants: Participant[];
  checklist: { id: string; text: string; done: boolean; done_by: string | null }[];
  subtasks: Subtask[];
  /** Subtasks this person can't open. */
  hidden_subtasks?: number;
  /** The task this one is a part of, when they may see it. */
  parent?: { id: string; title: string } | null;
  dependencies: { id: string; title: string; status: string; done: boolean }[];
  blockers: string[];
  comments: { id: string; author: string; kind: string; body: string; at: string }[];
  project: { id: string; name: string } | null;
  description?: string;
  priority?: string;
  owner_type?: string;
  series?: { id: string; frequency: string; interval: number; weekdays?: number[]; until: string | null; active: boolean } | null;
  /** What this person may do now, from the server. */
  can?: Record<string, boolean>;
  /** Display names for the usernames shown. */
  names?: Record<string, string>;
};

export type ActionSubject = { id: string; title: string; status: string; is_mine: boolean; can_manage: boolean; requires_verification: boolean; household?: { id: string; name: string } | null; can?: Record<string, boolean> };
export type TaskAction = { action: string; label: string; reason?: boolean; destructive?: boolean };

export const STATUS_LABELS: Record<string, string> = {
  draft: "Draft",
  proposed: "Proposed",
  awaiting_assignment: "Awaiting assignment",
  assigned: "Assigned",
  accepted: "Accepted",
  in_progress: "In progress",
  on_hold: "On hold",
  blocked: "Blocked",
  under_review: "Under review",
  completed: "Completed",
  verified: "Verified",
  rejected: "Completion rejected",
  cancelled: "Cancelled",
};

/** Filter groups for the list, as comma-separated status values the API accepts. */
export const STATUS_GROUPS = {
  open: "draft,proposed,awaiting_assignment,assigned,accepted,in_progress,on_hold,blocked,under_review,rejected",
  done: "completed,verified",
  cancelled: "cancelled",
} as const;
export type StatusGroup = keyof typeof STATUS_GROUPS;

export type Subtask = { id: string; title: string; status: string; assignee: string | null; due_date: string | null; overdue?: boolean };

/** "1 of 3 done", counting every subtask but the cancelled ones. */
export function subtaskProgress(subtasks: { status: string }[]): string | null {
  const counted = subtasks.filter((s) => s.status !== "cancelled");
  if (!counted.length) return null;
  return `${counted.filter((s) => s.status === "completed" || s.status === "verified").length} of ${counted.length} done`;
}

/** A subtask written in the New task form, before the task exists. */
export type NewSubtask = { title: string; assignee: string; due_date: string };

/** What the server is sent for them: blanks left out. */
export const newSubtaskBody = (rows: NewSubtask[]) =>
  rows.map((r) => ({ title: r.title, ...(r.assignee ? { assignee: r.assignee } : {}), ...(r.due_date ? { due_date: r.due_date } : {}) }));

/** The people a task is for; an older server only names one. */
export const doers = (t: { assignee: string | null; assignees?: string[] }): string[] => t.assignees || (t.assignee ? [t.assignee] : []);

/** "Ama", "Ama or Kofi", "Ama, Kofi or Esi": any one of them can do it. */
export function anyOf(names: string[]): string {
  return names.length < 2 ? names[0] || "" : `${names.slice(0, -1).join(", ")} or ${names[names.length - 1]}`;
}

export const PRIORITIES = ["critical", "high", "normal", "low", "optional"] as const;

export const ROLE: Record<string, string> = { support: "Helping", reviewer: "Reviewer", verifier: "Verifier", watcher: "Kept informed" };

export const REASON_PROMPT: Record<string, string> = {
  decline: "Why can't you take this on?",
  block: "What is blocking it?",
  reject: "What needs redoing?",
  reopen: "Why reopen it?",
  cancel: "Why cancel it?",
};

/** Every action in the order offered; the server's `can` says which apply. */
const ORDER: { action: string; label: string; reason?: boolean; destructive?: boolean }[] = [
  { action: "accept", label: "Accept" },
  { action: "start", label: "Start" },
  { action: "submit", label: "Mark done" },
  { action: "approve", label: "Approve the work" },
  { action: "reject", label: "Send back", reason: true },
  { action: "verify", label: "Verify" },
  { action: "publish", label: "Publish" },
  { action: "propose", label: "Propose it" },
  { action: "hold", label: "Put on hold" },
  { action: "block", label: "Report a blocker", reason: true },
  { action: "reopen", label: "Reopen", reason: true },
  { action: "archive", label: "Archive" },
  { action: "restore", label: "Restore" },
  { action: "decline", label: "Decline", reason: true, destructive: true },
  { action: "cancel", label: "Cancel task", reason: true, destructive: true },
];

export function actionsFor(t: ActionSubject): TaskAction[] {
  if (t.can) {
    const can = t.can;
    return ORDER.filter((a) => can[a.action]).map((a) =>
      a.action === "submit" ? { ...a, label: t.requires_verification ? "Submit for review" : "Mark done" }
        : a.action === "decline" && t.household ? { ...a, label: "Give it back" } : a);
  }
  const out: TaskAction[] = [];
  if (t.is_mine) {
    if (t.status === "assigned") out.push({ action: "accept", label: "Accept" });
    if (["assigned", "accepted", "on_hold", "blocked", "rejected"].includes(t.status)) out.push({ action: "start", label: "Start" });
    if (["accepted", "in_progress"].includes(t.status)) out.push({ action: "submit", label: t.requires_verification ? "Submit for review" : "Mark done" });
    if (t.status === "assigned") out.push({ action: "decline", label: "Decline", reason: true, destructive: true });
    if (["accepted", "in_progress", "on_hold"].includes(t.status)) out.push({ action: "block", label: "Report a blocker", reason: true });
  }
  if (t.can_manage) {
    if (["draft", "proposed"].includes(t.status)) out.push({ action: "publish", label: "Publish" });
    if (t.status === "under_review") {
      out.push({ action: "approve", label: "Approve the work" });
      out.push({ action: "reject", label: "Send back", reason: true });
    }
    if (t.status === "completed") out.push({ action: "verify", label: "Verify" });
    if (["completed", "verified"].includes(t.status)) out.push({ action: "reopen", label: "Reopen", reason: true });
    if (!["completed", "verified", "cancelled"].includes(t.status)) out.push({ action: "cancel", label: "Cancel task", reason: true, destructive: true });
  }
  return out;
}

export function statusLabel(status: string) {
  return STATUS_LABELS[status] || status.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}
