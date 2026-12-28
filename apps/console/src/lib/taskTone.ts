/** One set of colours for tasks, on Home and in Tasks, as in "For you" (dashboards/home.py): red when late, gray until accepted, yellow until finished, then green.
 *  The phone has the same (apps/family/lib/tasks.ts). */
export function taskTone(task: { status: string; overdue?: boolean }): "danger" | "neutral" | "warning" | "success" {
  if (["completed", "verified"].includes(task.status)) return "success";
  if (task.overdue) return "danger";
  return ["accepted", "in_progress", "on_hold", "blocked", "under_review"].includes(task.status) ? "warning" : "neutral";
}
