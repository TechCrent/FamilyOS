import assert from "node:assert/strict";
import { withoutMovedPages } from "./pageStack.ts";

const state = (...keys) => ({ index: keys.length - 1, routes: keys.map((key) => ({ key, name: key, params: { of: key } })) });
const keys = (s) => s.routes.map((r) => r.key);
const run = (before, after) => withoutMovedPages(before, after, (name) => `${name}-new`);

// A page brought forward from the middle becomes a new copy, with what it was asked to show.
const moved = run(state("home", "person", "house"), state("home", "house", "person"));
assert.deepEqual(keys(moved), ["home", "house", "person-new"]);
assert.deepEqual(moved.routes[2].params, { of: "person" });
assert.equal(moved.index, 2);

// The bottom page is gone back to as it is.
const back = run(state("home", "person", "house"), state("person", "house", "home"));
assert.deepEqual(keys(back), ["home"]);
assert.equal(back.index, 0);

// Opening, going back, replacing and staying put are left alone.
for (const [a, b] of [
  [state("home"), state("home", "person")],
  [state("home", "person", "house"), state("home", "person")],
  [state("home", "person"), state("home", "house")],
  [state("home", "person"), state("home", "person")],
]) assert.equal(run(a, b), b);

console.log("pageStack: ok");
