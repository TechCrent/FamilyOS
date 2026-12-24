import assert from "node:assert/strict";
import { chartKind, moneyTone, grouped, meter, niceScale, parts, segments, shortGroups, visibleRows } from "./chartModel.ts";

// Old form names still draw.
assert.equal(chartKind("pie"), "donut");
assert.equal(chartKind("line"), "area");
assert.equal(chartKind("nonsense"), "bars");

// Hidden groups and missing values are never drawn as zero.
assert.deepEqual(visibleRows([{ label: "A", value: 2 }, { label: "B", value: null }, { label: "C", value: 5, suppressed: true }]), [{ label: "A", value: 2 }]);

// "<group> · <series>" rows: months with in/out; a currency joins the group; "(estimate)" is dropped.
const g = grouped([
  { label: "Oct · in", value: 100 }, { label: "Oct · out", value: 40 },
  { label: "Nov · in", value: 80 }, { label: "Nov · out", value: null },
]);
assert.deepEqual(g.groups, ["Oct", "Nov"]);
assert.deepEqual(g.series, ["In", "Out"]);
assert.deepEqual(g.values, [[100, 40], [80, null]]);
assert.ok(shortGroups(g.groups));
const h = grouped([{ label: "Main house · planned (GHS)", value: 10 }, { label: "Main house · spent (GHS)", value: 7 }]);
assert.deepEqual(h.groups, ["Main house (GHS)"]);
assert.deepEqual(h.series, ["Planned", "Spent"]);
assert.deepEqual(grouped([{ label: "Dec · in (estimate)", value: 1 }]).groups, ["Dec"]);
assert.equal(grouped([{ label: "Plain", value: 1 }]), null);

// Part of a whole: counts out of their sum; money as the second row out of the first.
const seats = meter([{ label: "Filled", value: 3 }, { label: "Vacant", value: 1 }], true);
assert.equal(seats.share, 0.75);
const dues = meter([{ label: "Due", value: 200 }, { label: "Paid", value: 50 }, { label: "Outstanding", value: 150 }], false);
assert.equal(dues.share, 0.25);
assert.equal(dues.part.label, "Paid");
assert.deepEqual(dues.rest.map((r) => r.label), ["Outstanding"]);

// Donut parts: largest first, the tail folded into "Other" past six.
const many = parts(Array.from({ length: 8 }, (_, i) => ({ label: `P${i}`, value: i + 1 })), 6);
assert.equal(many.parts.length, 6);
assert.equal(many.parts[0].label, "P7");
assert.equal(many.parts[5].label, "Other");
assert.equal(many.parts[5].value, 1 + 2 + 3);
assert.equal(many.total, 36);
const segs = segments([0.5, 0.5], 2, 50);
assert.ok(segs[0].a1 < segs[1].a0); // a gap between parts

// Axis: clean steps from zero, and below zero when needed.
assert.deepEqual(niceScale([0, 7]).ticks, [0, 2, 4, 6, 8]);
const neg = niceScale([-30, 90]);
assert.ok(neg.min <= -30 && neg.max >= 90 && neg.ticks.includes(0));

// Money in green, money out red: by the series' name.
for (const n of ["In", "Income", "Paid", "in (estimate)"]) assert.equal(moneyTone(n), "in", n);
for (const n of ["Out", "Costs", "Spent", "Spending"]) assert.equal(moneyTone(n), "out", n);
for (const n of ["Planned", "Due", "Outstanding", "Inside", "Outreach"]) assert.equal(moneyTone(n), null, n);

console.log("chartModel: ok");
