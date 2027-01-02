import assert from "node:assert/strict";
import { addPayload, addPreview, addProblem, likelyType, moveTargets, roomsUnder } from "./propertyParts.ts";

const types = (...v) => v.map((value) => ({ value, label: value }));
assert.equal(likelyType({ here: null, types: types("parcel", "building", "room") }), "building");
assert.equal(likelyType({ here: { component_type: "building" }, types: types("floor", "room") }), "floor");
assert.equal(likelyType({ here: { component_type: "floor" }, types: types("unit", "room") }), "room");
assert.equal(likelyType({ here: { component_type: "room" }, types: [] }), "");

const many = { type: "room", many: true, name: "", count: "20", first: "101" };
assert.equal(addProblem(many), null);
assert.equal(addPreview(many, "Room"), "Adds Room 101 to Room 120.");
assert.deepEqual(addPayload(many, "f1"), { component_type: "room", parent_id: "f1", count: 20, first: 101, name: "" });
for (const bad of [{ count: "0" }, { count: "61" }, { count: "two" }, { first: "" }]) assert.ok(addProblem({ ...many, ...bad }));
assert.equal(addProblem({ type: "room", many: false, name: " ", count: "", first: "" }), "Name it.");
assert.deepEqual(addPayload({ type: "house", many: false, name: " Cabin ", count: "", first: "" }, null), { component_type: "house", parent_id: null, name: "Cabin" });

const all = [
  { id: "b", name: "Main", component_type: "building", parent: null },
  { id: "f", name: "First floor", component_type: "floor", parent: "b" },
  { id: "g", name: "Ground floor", component_type: "floor", parent: "b" },
  { id: "r", name: "Room 1", component_type: "room", parent: "f" },
  { id: "h", name: "Cabin", component_type: "house", parent: null },
];
assert.deepEqual(moveTargets(all, all[3]).map((t) => t.label), ["Cabin", "Main", "Main, Ground floor"], "not where it is now, never another room");
assert.deepEqual(moveTargets(all, all[1]).map((t) => t.label), ["Cabin"]);
assert.deepEqual(moveTargets(all, all[0]), []);
assert.deepEqual(roomsUnder(all, "b").map((r) => r.value), ["r"]);
assert.deepEqual(roomsUnder(all, null).map((r) => r.value), ["h", "r"]);
assert.deepEqual(roomsUnder(all, "g"), []);
console.log("propertyParts ok");
