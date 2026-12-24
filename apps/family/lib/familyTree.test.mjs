import assert from "node:assert/strict";
import { eldestAncestor, eventWhen, indexFamily, lifeYears, lineDown } from "./familyTree.ts";

const p = (id, generation, born, extra = {}) => ({ id, name: id, generation, deceased: false, branch: null, born, died: null, ...extra });
const parent = (from, to) => ({ id: `${from}-${to}`, from, to, type: "biological_parent" });
const data = {
  people: [p("kojo", 1, 1920, { deceased: true, died: 1990 }), p("efua", 1, 1925), p("yaw", 2, 1950), p("akosua", 2, 1952), p("ada", 3, 1980), p("kwame", 3, 1983), p("stranger", 3, 1981)],
  relationships: [
    parent("kojo", "yaw"), parent("efua", "yaw"), { id: "m", from: "kojo", to: "efua", type: "spouse" },
    parent("yaw", "ada"), parent("yaw", "kwame"), parent("akosua", "ada"), parent("akosua", "kwame"),
    { id: "loop", from: "ada", to: "ada", type: "biological_parent" },
  ],
};

const fam = indexFamily(data);
assert.deepEqual(fam.parents("ada").map((x) => x.id), ["yaw", "akosua"]);
assert.deepEqual(fam.children("yaw").map((x) => x.id), ["ada", "kwame"], "eldest first");
assert.deepEqual(fam.partners("efua").map((x) => x.id), ["kojo"]);
assert.deepEqual(fam.siblings("kwame").map((x) => x.id), ["ada"]);
assert.deepEqual(fam.parents("stranger"), []);

assert.equal(eldestAncestor(data).id, "kojo", "heads the most descendants");
assert.equal(eldestAncestor(data, "kwame").id, "kojo", "the furthest ancestor up from me");
// A spouse who married in, born later and with no parents recorded, and an elder whose birth year is hidden.
const inlaw = {
  people: [...data.people.map((x) => (x.id === "kojo" ? { ...x, born: null } : x)), p("esi", 1, 1988)],
  relationships: [...data.relationships, { id: "esi-kwame", from: "esi", to: "kwame", type: "spouse" }],
};
const couple = ["kojo", "efua"];
assert.ok(couple.includes(eldestAncestor(inlaw).id), "a spouse who married in never wins for having no parents");
assert.ok(couple.includes(eldestAncestor(inlaw, "esi").id), "married in: through my partner's line");
assert.ok(couple.includes(eldestAncestor(inlaw, "kwame").id));
assert.deepEqual(lineDown(data, "kojo", "kwame"), ["kojo", "yaw", "kwame"]);
assert.equal(lineDown(data, "kojo", "stranger"), null, "no line to someone outside the branch");

assert.equal(lifeYears({ born: 1920, died: 1990, deceased: true }), "1920 – 1990");
assert.equal(lifeYears({ born: 1980, died: null, deceased: false }), "b. 1980");
assert.equal(lifeYears({ born: null, died: null, deceased: false }), "");

assert.equal(eventWhen("1980-03-04", "exact"), "4 March 1980");
assert.equal(eventWhen("1980-03-01", "month"), "March 1980");
assert.equal(eventWhen("1980-01-01", "year"), "1980");
assert.equal(eventWhen("1980-01-01", "estimated"), "c. 1980");
assert.equal(eventWhen("1980-01-01", "exact", true), "c. 1 January 1980");
assert.equal(eventWhen(null, "exact"), "Date unknown");
assert.equal(eventWhen("1980-01-01", "unknown"), "Date unknown");

console.log("family tree ok");
