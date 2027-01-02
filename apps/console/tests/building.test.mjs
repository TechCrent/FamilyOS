import assert from "node:assert/strict";
import { costSaid, figureLines, optionalMoney, overBudget, paymentProblem, paymentSaid, paymentTone, statusAction } from "../src/lib/building.ts";

const f = { budget: "1000.00", agreed: "1200.00", waiting_for_a_yes: "0.00", paid: "500.00", waiting_for_keeper: "0.00", asked: "100.00", left: "600.00" };
assert.deepEqual(figureLines(f).map((l) => l.label), ["Budget", "Agreed", "Paid", "Asked for", "Left to pay"]);
assert.deepEqual(figureLines({ ...f, budget: null, paid: null, asked: null, left: null, waiting_for_keeper: null }).map((l) => l.label), ["Agreed"], "what they may not see isn't shown as nothing");
assert.deepEqual(figureLines(null), []);
assert.ok(overBudget(f) && !overBudget({ ...f, budget: null }) && !overBudget(null));
assert.equal(paymentTone({ state: "paid" }), "out");
for (const state of ["asked", "waiting", "undone", "declined"]) assert.equal(paymentTone({ state }), "move");
assert.equal(paymentProblem("600", "600.00", "GHS"), null);
assert.equal(paymentProblem("600.01", "600.00", "GHS"), "Only GHS 600.00 is left of this cost.");
assert.equal(paymentProblem("9999", null, "GHS"), null, "someone who can't see what is left is answered by the server");
assert.ok(paymentProblem("0", null, "GHS") && paymentProblem("", null, "GHS"));
assert.equal(optionalMoney(""), null);
assert.ok(optionalMoney("abc"));
assert.equal(statusAction({ status: "planned" }, "going"), "Start the work");
assert.equal(statusAction({ status: "stopped" }, "going"), "Start again");
assert.equal(costSaid({ status: "waiting" }), "Sent. Another adult has to say yes first.");
assert.equal(paymentSaid({ state: "waiting", waiting_for: "Ama" }), "Recorded. It counts once Ama confirms it.");
assert.equal(paymentSaid({ state: "asked" }), "Asked for.");

