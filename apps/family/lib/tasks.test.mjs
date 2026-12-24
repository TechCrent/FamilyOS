import assert from "node:assert/strict";
import { actionsFor } from "./tasks.ts";

const base = { id: "t", title: "T", is_mine: false, can_manage: false, requires_verification: false };
const names = (s) => actionsFor({ ...base, ...s }).map((a) => a.action);

assert.deepEqual(names({ status: "assigned", is_mine: true }), ["accept", "start", "decline"]);
assert.deepEqual(names({ status: "in_progress", is_mine: true }), ["submit", "block"]);
assert.equal(actionsFor({ ...base, status: "in_progress", is_mine: true, requires_verification: true })[0].label, "Submit for review");
assert.deepEqual(names({ status: "under_review", can_manage: true }), ["approve", "reject", "cancel"]);
assert.deepEqual(names({ status: "completed", can_manage: true }), ["verify", "reopen"]);
assert.deepEqual(names({ status: "in_progress" }), [], "a bystander gets no actions");
assert.ok(actionsFor({ ...base, status: "assigned", is_mine: true }).find((a) => a.action === "decline").reason, "declining needs a reason");

console.log("task actions ok");
