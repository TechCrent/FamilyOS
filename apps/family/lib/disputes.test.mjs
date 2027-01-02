import assert from "node:assert/strict";
import { decidedLately, decisionLine, disputeLine, openLabel, outcome } from "./disputes.ts";

const now = (over) => ({ id: "1", status: "open", status_label: "", by: "Ama", reason: "Wrong", answer: "", closed_at: null, can_withdraw: false, ...over });
const d = (over) => ({ can: false, verdict: "rejected", by: "Yaw", reason: "Too much", current: null, ...over });

assert.equal(decisionLine(d()), "Rejected by Yaw: Too much");
assert.equal(decisionLine(d({ verdict: "approved", reason: "" })), "Approved by Yaw");
assert.equal(decisionLine(null), null, "an older server sends nothing");
assert.equal(decisionLine(undefined), null);
assert.equal(disputeLine(d()), null);
assert.equal(disputeLine(d({ current: now() })), "Disputed by Ama, waiting for the console");
assert.equal(disputeLine(d({ current: now({ status: "vote" }) })), "Disputed by Ama, the family is voting");
assert.equal(disputeLine(d({ current: now({ status: "kept", answer: "It's right" }) })), "Disputed by Ama, and kept: It's right");
assert.deepEqual(outcome(d({ verdict: "approved", reason: "Fees", current: now({ status: "changed", answer: "Fees" }) })), ["Changed after a dispute: Fees"], "said once");
assert.deepEqual(outcome(d({ current: now() })), ["Rejected by Yaw: Too much", "Disputed by Ama, waiting for the console"]);
assert.deepEqual(outcome(undefined), []);
assert.equal(openLabel(d({ current: now() })).label, "Disputed");
assert.equal(openLabel(d({ current: now({ status: "vote" }) })).label, "Family voting");
assert.equal(openLabel(d({ current: now({ status: "kept" }) })), null);
assert.equal(openLabel(undefined), null);

const today = Date.parse("2026-12-31T12:00:00Z");
assert.equal(decidedLately(d(), today), false);
assert.equal(decidedLately(d({ can: true }), today), true);
assert.equal(decidedLately(d({ current: now() }), today), true);
assert.equal(decidedLately(d({ current: now({ status: "kept", closed_at: "2026-12-20T00:00:00Z" }) }), today), true);
assert.equal(decidedLately(d({ current: now({ status: "kept", closed_at: "2026-10-20T00:00:00Z" }) }), today), false);
console.log("disputes ok");
