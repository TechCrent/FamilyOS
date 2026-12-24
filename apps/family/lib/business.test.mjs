import assert from "node:assert/strict";
import { canAddMilestone, canFinishMilestone, contractActions, percentProblem, projectLive, standingWords } from "./business.ts";

const editor = { my_access: ["basic", "read:contracts", "edit:contracts", "read:projects", "edit:projects"] };
const reader = { my_access: ["basic", "read:contracts", "read:projects"] };

assert.equal(standingWords({ my_access: ["basic", "manage", "owner"] }), "You own it");
assert.equal(standingWords({ my_access: ["basic", "manage"] }), "You manage it");
assert.equal(standingWords(reader), "You work in it");
assert.equal(standingWords({ my_access: ["basic"] }), null, "the family registry only");

assert.deepEqual(contractActions({ status: "active" }, editor), ["end", "dispute"]);
assert.deepEqual(contractActions({ status: "disputed" }, editor), ["end"]);
assert.deepEqual(contractActions({ status: "ended" }, editor), []);
assert.deepEqual(contractActions({ status: "active" }, reader), [], "reading isn't editing");

assert.equal(projectLive({ status: "active" }), true);
assert.equal(projectLive({ status: "completed" }), false);
assert.equal(canAddMilestone({ status: "active" }, editor), true);
assert.equal(canAddMilestone({ status: "cancelled" }, editor), false);
assert.equal(canAddMilestone({ status: "active" }, reader), false);
assert.equal(canFinishMilestone({ status: "open" }, editor), true);
assert.equal(canFinishMilestone({ status: "done" }, editor), false);
assert.equal(canFinishMilestone({ status: "open" }, reader), false);

assert.equal(percentProblem(""), null);
assert.equal(percentProblem("40"), null);
assert.match(percentProblem("120"), /percentage/);

console.log("business ok");
