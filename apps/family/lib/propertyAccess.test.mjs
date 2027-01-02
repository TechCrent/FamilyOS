import assert from "node:assert/strict";
import { accessPayload, accessProblem, accessWords, rightsFor } from "./propertyAccess.ts";

const f = { who: "ama", part: "", rights: ["view", "finance"], purpose: " Rent ", until: "" };
assert.equal(accessProblem(f), null);
assert.ok(accessProblem({ ...f, who: "" }));
assert.ok(accessProblem({ ...f, purpose: " " }));
assert.deepEqual(accessPayload(f), { username: "ama", purpose: "Rent", actions: ["view", "finance"], component_ids: [], expires_on: null });
assert.deepEqual(accessPayload({ ...f, part: "r1" }).actions, ["view"], "money is never given for one part");
assert.ok(!rightsFor("r1").some((r) => ["finance", "documents"].includes(r.id)));
assert.equal(accessWords({ actions: ["maintenance", "view"], component_ids: ["r1"], expires_on: "2027-01-31" }, [{ value: "r1", label: "Room 1" }]), "Only Room 1 · Look after repairs · Until 31/01/2027");
assert.equal(accessWords({ actions: ["view"], component_ids: ["x"], expires_on: null }, []), "Only a closed part · See it");
assert.ok(accessProblem({ ...f, rights: [] }));
console.log("propertyAccess ok");
