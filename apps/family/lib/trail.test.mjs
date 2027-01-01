import assert from "node:assert/strict";
import { test } from "node:test";
import { closable, closeTo, crumbs, parentsOf } from "./trail.ts";
import { stepHistory } from "./stepHistory.ts";

const step = (level, label, log) => ({ key: label, level, label, close: log ? () => log.push(label) : undefined });
const words = (list) => list.map((c) => c.label).join(" › ");

test("a worker of a business reads from the list down to the person", () => {
  const steps = [step(3, "Esi Owusu", []), step(1, "People")];
  const line = crumbs(parentsOf("/business/12"), "Corner Hardware", steps);
  assert.equal(words(line), "Business › Corner Hardware › People › Esi Owusu");
  assert.deepEqual(line.map((c) => c.to), [0, 0, 0, null]);
});

test("a page of the bar is named only when something is open in it, and a section under More replaces it", () => {
  assert.equal(words(crumbs(parentsOf("/business/12"), "Corner Hardware", [step(1, "People")])), "Business › Corner Hardware");
  assert.equal(words(crumbs(parentsOf("/property/12"), "Accra house", [step(1, "More"), step(1, "Rooms", [])])), "Property › Accra house › Rooms");
});

test("one thing alone needs no line, and a list or a form for something new has no parent", () => {
  assert.deepEqual(crumbs([], "Accra house", []), []);
  assert.deepEqual(parentsOf("/businesses"), []);
  assert.deepEqual(parentsOf("/person/new"), []);
  assert.equal(words(crumbs(parentsOf("/debts"), "Debts between people", [])), "Finance › Debts between people");
  assert.equal(words(crumbs(parentsOf("/investment/4"), "T-bill", [])), "Finance › Investments › T-bill");
});

test("closing goes from the inside out and keeps what was asked", () => {
  const log = [];
  const steps = [step(3, "House", log), step(4, "Roof", log), step(1, "Building", log)];
  assert.equal(closable(steps).length, 3);
  closeTo(steps, 1);
  assert.deepEqual(log, ["Roof", "House"]);
});

/** A small browser: entries, a position, and popstate for every move. */
function browser() {
  const entries = [{ id: "list" }, { id: "page" }];
  let at = 1;
  let heard;
  const seen = []; // the Backs the navigation library is told about
  const win = {
    history: {
      get state() { return entries[at]; },
      pushState(s) { entries.splice(at + 1); entries.push(s); at += 1; },
      go(n) { at += n; let stopped = false; heard({ stopImmediatePropagation: () => { stopped = true; } }); if (!stopped) seen.push(entries[at].id); },
    },
    location: { href: "/business/12" },
    addEventListener: (_t, f) => { heard = f; },
  };
  return { win, seen, at: () => at };
}
function page(h) {
  const open = [];
  h.add({ count: () => open.length, closeTo: (n) => open.splice(n) });
  return { open, start: (x) => { open.push(x); h.sync(); } };
}

test("the browser's Back closes what is open, one at a time, then leaves the page", () => {
  const b = browser();
  const p = page(stepHistory(b.win));
  p.start("Esi");
  p.start("job");
  b.win.history.go(-1);
  assert.deepEqual(p.open, ["Esi"]);
  b.win.history.go(-1);
  assert.deepEqual([p.open.length, b.seen], [0, []]);
  b.win.history.go(-1);
  assert.deepEqual(b.seen, ["list"]);
});

test("an entry left by something closed another way is passed over", () => {
  const b = browser();
  const p = page(stepHistory(b.win));
  p.start("Esi");
  p.open.length = 0;
  b.win.history.go(-1);
  assert.deepEqual(b.seen, ["list"]);
});

test("the page's own arrow uses the same entries, and leaving clears them first", () => {
  const b = browser();
  const h = stepHistory(b.win);
  const p = page(h);
  p.start("Esi");
  h.back(0);
  assert.deepEqual([p.open.length, b.at()], [0, 1]);
  p.start("Kofi");
  let left = 0;
  h.back(0, () => { left += 1; });
  assert.deepEqual([p.open.length, b.at(), left, b.seen], [0, 1, 1, []]);
});
