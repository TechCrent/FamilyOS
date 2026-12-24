import assert from "node:assert/strict";
import { joined, kindLabel, mentoringActions, nextStatuses, recordMeta, scoreProblem, sectionLabel, statusNeeds, verificationTone, verificationWord } from "./education.ts";

assert.equal(sectionLabel("current_study"), "Where and what I study now");
assert.equal(sectionLabel("new_section"), "New section");
assert.equal(kindLabel("funding_application"), "Funding applications");

assert.deepEqual(nextStatuses("planned"), ["application_preparing", "application_submitted", "enrolled", "withdrawn"]);
assert.deepEqual(nextStatuses("completed"), ["graduated"]);
assert.deepEqual(nextStatuses("unknown"), []);

assert.equal(statusNeeds("withdrawn"), "reason");
assert.equal(statusNeeds("suspended"), "reason");
assert.equal(statusNeeds("completed"), "date");
assert.equal(statusNeeds("admitted"), "date");
assert.equal(statusNeeds("active"), null);

assert.equal(verificationWord("self_reported"), "Self-reported");
assert.equal(verificationWord("documented"), "Documented");
assert.equal(verificationWord("verified"), "Verified");
assert.equal(verificationTone("verified"), "success");
assert.equal(verificationTone("self_reported"), "warning");

assert.equal(recordMeta({ id: "1", verification: "self_reported", period: "2025 S1", credits: "3", status: "in_progress" }), "2025 S1 · 3 credits · In progress");
assert.equal(recordMeta({ id: "2", verification: "self_reported" }), "");

assert.equal(scoreProblem(""), "Write a score.");
assert.equal(scoreProblem("70"), null);
assert.equal(scoreProblem("18.5"), null);
assert.match(scoreProblem("whole numbers"), /number/);

assert.equal(joined({ me: null }), false);
assert.equal(joined({ me: { attended: [] } }), true);
assert.deepEqual(mentoringActions({ status: "proposed", my_role: ["mentee"], notes: [] }), { respond: true, note: false });
assert.deepEqual(mentoringActions({ status: "active", my_role: ["mentee"], notes: [] }), { respond: false, note: true });
assert.deepEqual(mentoringActions({ status: "active", my_role: ["guardian"] }), { respond: false, note: false });

console.log("education ok");
