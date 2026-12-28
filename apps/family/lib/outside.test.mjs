import assert from "node:assert/strict";
import { dueFirst, isOrganisation, keptBy, newestFirst, rowsFor, scopeOf, summaryProblem } from "./outside.ts";

const r = (id, name, scope, extra = {}) => ({ id, counterpart_name: name, scope, importance: "normal", ...extra });
const rows = [r("1", "Zed", "family"), r("2", "Bank", "institutional"), r("3", "Ama", "family", { importance: "high" }), r("4", "Pal", "personal"), r("5", "Shop", "business")];
assert.deepEqual(rowsFor("family", rows).map((x) => x.id), ["3", "2", "1"], "important first, then by name; both kinds of family record");
assert.deepEqual(rowsFor("people", rows).map((x) => x.id), ["4"]);
assert.deepEqual(rowsFor("business", rows).map((x) => x.id), ["5"]);
assert.equal(scopeOf("family"), "");
assert.equal(scopeOf("people"), "personal");

assert.equal(isOrganisation({ counterpart_kind: "institution" }), true);
assert.equal(isOrganisation({ counterpart_kind: "person" }), false);
assert.equal(keptBy({ scope: "personal", is_owner: true, owner: "Kofi", representing: false }), null);
assert.equal(keptBy({ scope: "personal", is_owner: false, owner: "Kofi", representing: false }), "Shared by Kofi");
assert.equal(keptBy({ scope: "personal", is_owner: false, owner: "Kofi", representing: true }), "For Kofi");
assert.equal(keptBy({ scope: "family", is_owner: false, owner: "Esi", representing: false }), "Esi");

const rem = (id, due, extra = {}) => ({ id, due_on: due, overdue: false, completed: false, ...extra });
assert.deepEqual(dueFirst([rem("a", "2027-01-02"), rem("b", "2026-12-01", { overdue: true }), rem("c", "2026-12-30"), rem("d", "2026-12-01", { completed: true })]).map((x) => x.id), ["b", "c", "a"]);
assert.deepEqual(newestFirst([{ id: "a", occurred_on: "2026-01-01" }, { id: "b", occurred_on: null }, { id: "c", occurred_on: "2026-06-01" }]).map((x) => x.id), ["c", "a", "b"]);
assert.ok(summaryProblem("  "));
assert.equal(summaryProblem("Called about the lease."), null);
console.log("outside ok");
