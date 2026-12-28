import assert from "node:assert/strict";
import { actionsFor, newSubtaskBody, subtaskProgress, taskTone } from "./tasks.ts";

const base = { id: "t", title: "T", is_mine: false, can_manage: false, requires_verification: false };
const names = (s) => actionsFor({ ...base, ...s }).map((a) => a.action);

assert.deepEqual(names({ status: "assigned", is_mine: true }), ["accept", "start", "decline"]);
assert.deepEqual(names({ status: "in_progress", is_mine: true }), ["submit", "block"]);
assert.equal(actionsFor({ ...base, status: "in_progress", is_mine: true, requires_verification: true })[0].label, "Submit for review");
assert.deepEqual(names({ status: "under_review", can_manage: true }), ["approve", "reject", "cancel"]);
assert.deepEqual(names({ status: "completed", can_manage: true }), ["verify", "reopen"]);
assert.deepEqual(names({ status: "in_progress" }), [], "a bystander gets no actions");
assert.ok(actionsFor({ ...base, status: "assigned", is_mine: true }).find((a) => a.action === "decline").reason, "declining needs a reason");

assert.equal(subtaskProgress([]), null);
assert.equal(subtaskProgress([{ status: "cancelled" }]), null, "cancelled ones don't count");
assert.equal(subtaskProgress([{ status: "completed" }, { status: "verified" }, { status: "assigned" }, { status: "cancelled" }]), "2 of 3 done");
assert.deepEqual(newSubtaskBody([{ title: "Book the hall", assignee: "", due_date: "" }, { title: "Drinks", assignee: "kofi", due_date: "2026-12-30" }]),
  [{ title: "Book the hall" }, { title: "Drinks", assignee: "kofi", due_date: "2026-12-30" }]);

assert.equal(taskTone({ status: "assigned" }), "neutral");
for (const status of ["accepted", "in_progress", "on_hold", "blocked", "under_review"]) assert.equal(taskTone({ status }), "warning", status);
assert.equal(taskTone({ status: "assigned", overdue: true }), "danger", "late is red whatever the status");
assert.equal(taskTone({ status: "in_progress", overdue: true }), "danger");
assert.equal(taskTone({ status: "completed" }), "success");

console.log("task actions ok");
