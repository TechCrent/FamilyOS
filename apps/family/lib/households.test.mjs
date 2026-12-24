import assert from "node:assert/strict";
import { checklistsToDo, dateProblem, hasPower, quantityProblem, shoppingActions, standing, stockActions, visitNext } from "./households.ts";

const member = { powers: [] };
const approver = { powers: ["approve_requests"] };
const admin = { powers: ["all"] };

assert.equal(hasPower(admin, "manage_supplies"), true);
assert.equal(hasPower(approver, "manage_supplies"), false);

assert.equal(standing({ my_view: "admin", my_powers: [] }), "You run this household");
assert.equal(standing({ my_view: "limited", my_powers: [] }), "Your work here");

const asked = { id: "1", name: "Rice", quantity: "1", unit: "each", status: "requested", automatic: false, requested_by: "kofi", approved_by: null, shopper: null, note: "" };
assert.deepEqual(shoppingActions(asked, "ada", approver), ["approve", "decline"]);
assert.deepEqual(shoppingActions(asked, "kofi", approver), [], "nobody approves what they asked for");
assert.deepEqual(shoppingActions(asked, "ada", member), []);
const approved = { ...asked, status: "approved", shopper: "ada" };
assert.deepEqual(shoppingActions(approved, "ada", member), ["bought"], "the named shopper marks it bought");
assert.deepEqual(shoppingActions(approved, "kofi", member), []);
assert.deepEqual(shoppingActions(approved, "kofi", { powers: ["manage_supplies"] }), ["bought"]);

const shared = { id: "s", name: "Soap", category: "", unit: "bar", quantity: "3", counted_quantity: null, counted_at: null, reorder_level: null, low: false, holding: "shared", expired: false, mine: false };
assert.deepEqual(stockActions(shared, member), ["use"]);
assert.deepEqual(stockActions({ ...shared, mine: true }, member), ["use", "add", "count"]);
assert.deepEqual(stockActions(shared, { powers: ["manage_supplies"] }), ["use", "add", "count"]);

const runs = [
  { id: "a", name: "Kitchen", tasks: [], due_on: "2026-11-24", status: "pending", assignee: "ada" },
  { id: "b", name: "Yard", tasks: [], due_on: "2026-11-24", status: "pending", assignee: "kofi" },
  { id: "c", name: "Bath", tasks: [], due_on: "2026-11-23", status: "done", assignee: "ada" },
];
assert.deepEqual(checklistsToDo(runs, "ada", member).map((r) => r.id), ["a"]);
assert.deepEqual(checklistsToDo(runs, "ada", { powers: ["organise_activities"] }).map((r) => r.id), ["a", "b"]);

assert.equal(visitNext({ id: "v", guest_name: "Esi", arrives_on: "2026-11-24", leaves_on: null, host: "ada", staff_preparation: "", status: "expected" }, "ada"), "arrived");
assert.equal(visitNext({ id: "v", guest_name: "Esi", arrives_on: "2026-11-24", leaves_on: null, host: "ada", staff_preparation: "", status: "arrived" }, "ada"), "departed");
assert.equal(visitNext({ id: "v", guest_name: "Esi", arrives_on: "2026-11-24", leaves_on: null, host: "kofi", staff_preparation: "", status: "expected" }, "ada"), null);

assert.equal(quantityProblem("2"), null);
assert.equal(quantityProblem("1.5"), null);
assert.match(quantityProblem("0"), /above zero/);
assert.match(quantityProblem("two"), /number/);
assert.equal(dateProblem("2026-11-24"), null);
assert.match(dateProblem("24/11/2026"), /day\/month\/year/);

console.log("households ok");
