import assert from "node:assert/strict";
import {
  allowed, buildCan, canSee, captionPlacement, closeTopLayer, findStep, findTargets, inView, layerCount, openLayer, pressOf, progressOf, registerTarget, roomForCaption, samePath, shouldOffer, spotlightRect, topLayer, topmost, usableSteps, visibleTours, waitForTargets,
} from "./tour.ts";

const step = (target, extra = {}) => ({ target, text: target, ...extra });

// What a person has.
const child = buildCan({ permissions: ["d08.calendar.read"], adult: false }, ["d15.welfare.officer"]);
const adult = buildCan({ permissions: [], adult: true }, ["d15.welfare.officer"]);
const officer = buildCan({ permissions: ["d15.welfare.officer"], adult: true }, ["d15.welfare.officer"]);
assert.equal(child.has("adult"), false);
assert.equal(adult.has("adult"), true);
assert.equal(officer.has("officer"), true);
assert.equal(buildCan(null).size, 0);

// Rules of "needs".
assert.equal(allowed(undefined, child), true);
assert.equal(allowed("adult", child), false);
assert.equal(allowed("adult", adult), true);
assert.equal(allowed("adult|perm:d05.", buildCan({ permissions: ["d05.property.read"] })), true, "a right in that area is enough");
assert.equal(allowed("adult|perm:d05.", child), false);
assert.equal(allowed("perm:d05.", buildCan({ permissions: ["d050.x"] })), false, "a prefix is a whole code part");

// Step filtering: what they may not have is never listed; areas with nothing left are not offered.
const steps = [step("a"), step("b", { needs: "adult" }), step("c")];
assert.deepEqual(usableSteps(steps, child).map((s) => s.target), ["a", "c"]);
assert.deepEqual(usableSteps(steps, adult).map((s) => s.target), ["a", "b", "c"]);
const tours = [
  { id: "x", label: "X", meta: "", icon: 0, guides: [{ id: "g", title: "G", steps }] },
  { id: "circle", label: "Circle", meta: "", icon: 0, needs: "adult", guides: [{ id: "g", title: "G", steps }] },
  { id: "only", label: "Only", meta: "", icon: 0, guides: [{ id: "g", title: "G", steps: [step("z", { needs: "officer" })] }] },
];
assert.deepEqual(visibleTours(tours, child).map((t) => t.id), ["x"], "under-18s see only what they have");
assert.deepEqual(visibleTours(tours, adult).map((t) => t.id), ["x", "circle"]);
assert.deepEqual(visibleTours(tours, officer).map((t) => t.id), ["x", "circle", "only"]);

// Skip rules: a part that isn't there is skipped, never an error or a stuck tour.
const present = new Set(["a", "c", "d"]);
const locate = async (s) => (present.has(s.target) ? { at: s.target } : null);
const four = [step("a"), step("missing"), step("c"), step("d")];
const skipped = new Set();
let hit = await findStep(four, 0, 1, locate, skipped);
assert.equal(hit.index, 0);
hit = await findStep(four, 1, 1, locate, skipped);
assert.equal(hit.index, 2, "the missing one is passed over");
assert.deepEqual([...skipped], [1]);
hit = await findStep(four, 1, -1, locate, skipped);
assert.equal(hit.index, 0, "going back skips it too, without asking again");
assert.equal(await findStep([step("nope"), step("nada")], 0, 1, locate, new Set()), null, "nothing to show: the tour ends");
assert.equal(await findStep(four, 4, 1, locate, new Set()), null, "past the end");

// Progress counts what is really shown.
assert.deepEqual(progressOf(0, 4, new Set()), { at: 1, of: 4 });
assert.deepEqual(progressOf(2, 4, new Set([1])), { at: 2, of: 3 });
assert.deepEqual(progressOf(3, 4, new Set([1, 2])), { at: 2, of: 2 });

// Parts register, show only while their screen is in front, and are waited for.
const node = (y) => ({ measureInWindow: (done) => done(0, y, 100, 40) });
let front = false;
const off = registerTarget("row", node(300), () => front);
const off2 = registerTarget("row", node(120), () => front);
assert.equal(findTargets("row").length, 0, "a screen behind is not found");
front = true;
assert.equal(findTargets("row").length, 2);
assert.deepEqual(topmost([{ x: 0, y: 300, width: 1, height: 1 }, { x: 0, y: 120, width: 1, height: 1 }]).y, 120, "the first row of a list");
assert.equal(topmost([]), null);
off(); off2();
assert.equal(findTargets("row").length, 0);
const started = Date.now();
assert.deepEqual(await waitForTargets("never", 200, 20), [], "gives up after the time");
assert.ok(Date.now() - started >= 180);
setTimeout(() => { const o = registerTarget("late", node(10)); setTimeout(o, 1000); }, 60);
assert.equal((await waitForTargets("late", 1000, 20)).length, 1, "a screen that opens a moment later is found");

// Paths and drawing.
assert.equal(samePath("/more?x=1", "/more"), true);
assert.equal(samePath("/more/", "/more"), true);
assert.equal(samePath("/home", "/more"), false);
assert.equal(samePath(null, "/more"), false);
const win = { width: 400, height: 800 };
const area = { top: 12, bottom: 788 };
assert.deepEqual(spotlightRect({ x: 10, y: 100, width: 50, height: 40 }, win), { x: 4, y: 92, width: 64, height: 56 }, "grown by a margin, kept inside");
const edge = spotlightRect({ x: 380, y: 780, width: 40, height: 40 }, win);
assert.ok(edge.x + edge.width <= 396 && edge.y + edge.height <= 796);
assert.equal(inView({ x: 0, y: 200, width: 10, height: 40 }, { top: 100, bottom: 700 }), true);
assert.equal(inView({ x: 0, y: 690, width: 10, height: 40 }, { top: 100, bottom: 700 }), false);
assert.equal(captionPlacement({ x: 0, y: 100, width: 50, height: 50 }, area, 150).place, "below");
assert.equal(captionPlacement({ x: 0, y: 700, width: 50, height: 50 }, area, 150).place, "above");
assert.equal(captionPlacement({ x: 0, y: 300, width: 50, height: 480 }, area, 300).place, "top");

// What is taught can be seen: never a sliver, and the caption never covers it.
assert.equal(canSee({ x: 0, y: 780, width: 50, height: 60 }, area), false, "under the edge");
assert.equal(canSee({ x: 0, y: 700, width: 50, height: 60 }, area), true);
for (const spot of [{ x: 0, y: 20, width: 50, height: 760 }, { x: 0, y: 200, width: 50, height: 500 }, { x: 0, y: 730, width: 50, height: 50 }, { x: 0, y: 14, width: 50, height: 40 }]) {
  const lit = roomForCaption(spot, area, 180);
  const at = captionPlacement(lit, area, 180);
  assert.ok(lit.height >= 40, "still lit");
  assert.ok(at.top >= area.top && at.top + 180 <= area.bottom, "the caption is on the screen");
  assert.ok(at.top >= lit.y + lit.height || at.top + 180 <= lit.y, "and never over the part");
}

// Pop-up sheets: only the front one's parts are found, and pressing goes to the right part.
let pressed = "";
const under = node(1), inSheet = node(2);
const offs = [registerTarget("tap:Add", under, () => true, () => { pressed = "screen"; }), registerTarget("tap:Add", inSheet, () => true, () => { pressed = "sheet"; }, 7)];
assert.deepEqual(findTargets("tap:Add"), [under]);
let closed = false;
const shut = openLayer({ id: 7, close: () => { closed = true; } });
assert.equal(topLayer(), 7);
assert.deepEqual(findTargets("tap:Add"), [inSheet], "the screen under a sheet is left alone");
pressOf("tap:Add", inSheet)();
assert.equal(pressed, "sheet");
closeTopLayer();
assert.equal(closed, true);
shut();
assert.equal(layerCount(), 0);
assert.deepEqual(findTargets("tap:Nope|tap:Add"), [under], "either one");
assert.deepEqual(findTargets("tap:A*"), [under], "a label that changes");
offs.forEach((o) => o());

// Offered once, and never on top of anything else.
const ok = { seen: false, signedIn: true, firstTime: false, firstSegment: "(tabs)", path: "/home", homePath: "/home", running: false };
assert.equal(shouldOffer(ok), true);
assert.equal(shouldOffer({ ...ok, seen: true }), false, "once");
assert.equal(shouldOffer({ ...ok, firstTime: true }), false, "not over first sign-in details");
assert.equal(shouldOffer({ ...ok, firstSegment: "my-details", path: "/my-details" }), false);
assert.equal(shouldOffer({ ...ok, firstSegment: "two-step", path: "/two-step" }), false, "not over a set-up");
assert.equal(shouldOffer({ ...ok, firstSegment: "unlock", path: "/unlock" }), false, "not over the lock");
assert.equal(shouldOffer({ ...ok, path: "/conversation/9" }), false, "not over a link or notice that opened something");
assert.equal(shouldOffer({ ...ok, signedIn: false }), false);
assert.equal(shouldOffer({ ...ok, running: true }), false);

console.log("tour ok");
