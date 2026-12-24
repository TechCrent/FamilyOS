import assert from "node:assert/strict";
import { contactProblem, priorityTone, supportRequestProblem } from "./welfare.ts";

assert.equal(priorityTone("critical"), "danger");
assert.equal(priorityTone("elevated"), "warning");
assert.equal(priorityTone("normal"), "neutral");

assert.equal(supportRequestProblem(true, "", "", "Need help with rent", "cat"), null);
assert.match(supportRequestProblem(true, "", "", "", "cat"), /summary/);
assert.match(supportRequestProblem(true, "", "", "x", ""), /kind of need/);
assert.match(supportRequestProblem(false, "", "", "x", "cat"), /who it is for/, "raising it for someone else needs who and why");
assert.equal(supportRequestProblem(false, "Auntie Esi", "She asked me to", "x", "cat"), null);

assert.match(contactProblem("", "024", "", ""), /name/);
assert.match(contactProblem("Kofi", "", "", ""), /phone number/);
assert.equal(contactProblem("Kofi", "", "", "kofi"), null);

console.log("welfare ok");
