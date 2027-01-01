import assert from "node:assert/strict";
import { ownershipWords, canDo, canRecordPayment, moneyProblem, shareProblem, workSteps, paymentSteps, reviewDecisions } from "./property.ts";

assert.equal(canDo({ my_access: ["basic", "maintenance"] }, "maintenance"), true);
assert.equal(canDo({ my_access: ["basic"] }, "maintenance"), false);
assert.equal(canDo({ my_access: ["owner"] }, "tenants"), true, "the owner may do everything");

assert.deepEqual(workSteps({ status: "reported" }, true), ["plan"]);
assert.deepEqual(workSteps({ status: "rejected" }, true), ["plan"]);
assert.deepEqual(workSteps({ status: "awaiting_approval" }, true), [], "an older server offers no decision");
assert.deepEqual(workSteps({ status: "awaiting_approval", allowed: ["cancel", "reject", "approve"] }, false), ["approve", "reject"], "the server decides, in a fixed order");
assert.deepEqual(workSteps({ status: "completed", allowed: ["not_fixed"] }, false), ["not_fixed"], "the reporter may say it isn't fixed");
assert.deepEqual(workSteps({ status: "approved" }, true), ["start", "complete"]);
assert.deepEqual(workSteps({ status: "in_progress" }, true), ["complete"]);
assert.deepEqual(workSteps({ status: "completed" }, true), [], "an older server offers no check");
assert.deepEqual(workSteps({ status: "reported" }, false), [], "only someone looking after the property");

assert.equal(canRecordPayment({ status: "active" }, { my_access: ["tenants"] }), true);
assert.equal(canRecordPayment({ status: "draft" }, { my_access: ["tenants"] }), false);
assert.equal(canRecordPayment({ status: "active" }, { my_access: ["basic"] }), false);

assert.equal(moneyProblem("250"), null);
assert.equal(moneyProblem("99.50"), null);
assert.match(moneyProblem(""), /amount/);
assert.equal(moneyProblem("", false), null);
assert.match(moneyProblem("1,000"), /like/);

assert.equal(shareProblem(""), null);
assert.equal(shareProblem("50"), null);
assert.match(shareProblem("150"), /percentage/);
assert.match(shareProblem("0"), /percentage/);

assert.equal(ownershipWords("collective"), "Family property");
assert.equal(ownershipWords("individual"), "Private");

console.log("property ok");

assert.deepEqual(paymentSteps({ allowed: ["accept", "reject"] }), ["accept", "reject"]);
assert.deepEqual(paymentSteps({}), [], "no list, no button");
assert.deepEqual(reviewDecisions({ can_review: true, review_decisions: ["reject"] }), ["reject"], "a sent-back registration can only be rejected");
assert.deepEqual(reviewDecisions({ can_review: true }), ["approve", "needs_information", "reject"]);
assert.deepEqual(reviewDecisions({ can_review: false, review_decisions: ["approve"] }), []);
