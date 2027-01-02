import assert from "node:assert/strict";
import { kindsFor, offerPayload, offerProblem, openCharges, operatorMeta, rentState, rentTone, sortOperators } from "./operators.ts";

const f = { business: "b", part: "", kind: "lease", starts: "2027-01-01", ends: "", limit: "", rent: "500", frequency: "monthly", notes: " x " };
assert.equal(offerProblem(f), null);
for (const bad of [{ business: "" }, { starts: "" }, { ends: "2026-12-31" }, { limit: "abc" }, { rent: "0" }]) assert.ok(offerProblem({ ...f, ...bad }));
assert.deepEqual(offerPayload(f), { business_id: "b", component_id: null, kind: "lease", starts_on: "2027-01-01", ends_on: null, repair_limit: "0", notes: "x", rent_amount: "500", rent_frequency: "monthly" });
assert.ok(!("rent_amount" in offerPayload({ ...f, kind: "management" })), "only a lease has rent");

const list = { agreements: [], can: { offer: true }, kinds: [{ value: "owned", label: "o" }, { value: "lease", label: "l" }], businesses: [{ id: "a", name: "A", same_owner: true }, { id: "b", name: "B", same_owner: false }] };
assert.deepEqual(kindsFor(list, "a").map((k) => k.value), ["owned", "lease"]);
assert.deepEqual(kindsFor(list, "b").map((k) => k.value), ["lease"]);

const paid = { status: "verified", my_record: "counted" };
assert.equal(rentTone(paid, "operator"), "out");
assert.equal(rentTone(paid, "owner"), "in");
assert.equal(rentTone({ status: "recorded" }, "owner"), "move");
assert.equal(rentTone({ status: "recorded", my_record: "waiting" }, "operator"), "move");
assert.equal(rentState({ status: "recorded", my_record: "waiting" }, "operator"), "Waiting for the account's keeper");
assert.equal(rentState({ status: "rejected", my_record: "counted" }, "operator"), "Not accepted");

const row = (id, status, starts_on) => ({ id, status, starts_on });
assert.deepEqual(sortOperators([row("1", "ended", "2026-01-01"), row("2", "active", "2026-01-01"), row("3", "offered", "2027-01-01")]).map((r) => r.id), ["3", "2", "1"]);
assert.equal(operatorMeta({ kind_label: "Lease", part: null, starts_on: "a", ends_on: "b" }, (d) => d, false), "Lease · The whole property · from a · to b");
assert.equal(openCharges({ charges: [{ paid_by_a_payment: true }, { paid_by_a_payment: false }] }).length, 1);
console.log("operators ok");
