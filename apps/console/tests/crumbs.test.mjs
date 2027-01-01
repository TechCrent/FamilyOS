import assert from "node:assert/strict";
import { buildTrail, orderedCrumbs, pageLabelFor, withoutParams, INNER_PARAMS } from "../src/lib/crumbs.ts";

const hit = [];
const c = (level, label, key = `k${level}`) => ({ key, level, label, close: () => hit.push(label) });

// Nothing open inside the page: no trail.
assert.deepEqual(buildTrail("Business", []), []);

// A record: Business > Corner Hardware; the page name leaves the record, the record is "here".
let trail = buildTrail("Business", [c(1, "Corner Hardware")]);
assert.deepEqual(trail.map((t) => t.label), ["Business", "Corner Hardware"]);
assert.equal(trail[1].go, null);
trail[0].go();
assert.deepEqual(hit.splice(0), ["Corner Hardware"]);

// Four levels, registered in any order: pressing an earlier item runs the close of the level after it.
const four = [c(3, "Esi Owusu"), c(1, "Corner Hardware"), c(2, "People")];
trail = buildTrail("Business", four);
assert.deepEqual(trail.map((t) => t.label), ["Business", "Corner Hardware", "People", "Esi Owusu"]);
trail[2].go();
assert.deepEqual(hit.splice(0), ["Esi Owusu"]);
trail[1].go();
assert.deepEqual(hit.splice(0), ["People"]);
trail[0].go();
assert.deepEqual(hit.splice(0), ["Corner Hardware"]);
assert.equal(trail[3].go, null);

// A level with no label is left out; the same level twice keeps the later one; levels may skip numbers.
assert.deepEqual(orderedCrumbs([c(1, "  "), c(2, "A", "a"), c(2, "B", "b")]).map((x) => x.label), ["B"]);
assert.deepEqual(buildTrail("Property", [c(1, "House"), c(3.01, "Floor 1"), c(3, "Block A")]).map((t) => t.label), ["Property", "House", "Block A", "Floor 1"]);

// Without a page name the first level leads.
assert.deepEqual(buildTrail(null, [c(1, "Only")]), []);
assert.deepEqual(buildTrail(null, [c(1, "A"), c(2, "B")]).map((t) => t.label), ["A", "B"]);

// The page name is the nav label of the longest matching path.
const pages = [{ href: "/command-centre", label: "Home" }, { href: "/command-centre/finance", label: "Finance" }, { href: "/command-centre/circle", label: "Circle home" }, { href: "/command-centre/circle/people", label: "Directory" }];
assert.equal(pageLabelFor("/command-centre/finance", pages), "Finance");
assert.equal(pageLabelFor("/command-centre/circle/people", pages), "Directory");
assert.equal(pageLabelFor("/command-centre/financeX", pages), "Home");
assert.equal(pageLabelFor("/elsewhere", pages), null);

// Leaving a level drops the inner parameters and keeps the rest.
assert.equal(withoutParams("id=1&tab=people&worker=9&view=x", INNER_PARAMS), "id=1&tab=people&view=x");
assert.equal(withoutParams("worker=9", INNER_PARAMS), "");
console.log("crumbs ok");
