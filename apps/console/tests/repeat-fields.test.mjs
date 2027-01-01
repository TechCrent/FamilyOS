import assert from "node:assert/strict";
import test from "node:test";
import { repeatFields, repeatFromValues, repeatLine, repeatProblem } from "../src/lib/repeatFields.ts";

test("nothing chosen means it doesn't repeat", () => {
  assert.equal(repeatFromValues({}), null);
  assert.equal(repeatFromValues({ repeat_frequency: "" }), null);
  assert.equal(repeatProblem({}, { max: 52 }), null);
});
test("weekly sends the ticked days, other kinds send none", () => {
  const v = { repeat_frequency: "weekly", repeat_every: "2", repeat_days: "0,2", repeat_until: "2027-03-01" };
  assert.deepEqual(repeatFromValues(v), { frequency: "weekly", interval: 2, weekdays: [0, 2], until: "2027-03-01" });
  assert.deepEqual(repeatFromValues({ ...v, repeat_frequency: "monthly" }), { frequency: "monthly", interval: 2, weekdays: [], until: "2027-03-01" });
  assert.deepEqual(repeatFromValues({ repeat_frequency: "daily", repeat_every: "" }), { frequency: "daily", interval: 1, weekdays: [], until: null });
});
test("problems: no due date, too many, last day before the first", () => {
  assert.match(repeatProblem({ repeat_frequency: "daily", repeat_every: "1" }, { max: 52 }), /due date/);
  assert.match(repeatProblem({ repeat_frequency: "daily", repeat_every: "53" }, { max: 52, start: "2027-01-01" }), /1 to 52/);
  assert.equal(repeatProblem({ repeat_frequency: "daily", repeat_every: "99" }, { max: 99, start: "2027-01-01" }), null);
  assert.match(repeatProblem({ repeat_frequency: "daily", repeat_every: "1", repeat_until: "2026-12-31" }, { max: 52, start: "2027-01-01" }), /before/);
});
test("the line reads plainly", () => {
  assert.equal(repeatLine({ frequency: "daily" }), "Every day");
  assert.equal(repeatLine({ frequency: "weekly", interval: 2, weekdays: [0, 2] }), "Every 2 weeks on Mon, Wed");
  assert.equal(repeatLine({ frequency: "monthly", weekdays: [1] }), "Every month");
});
test("fields: optional one starts with a blank choice and hides the rest until chosen", () => {
  const f = repeatFields({ optional: true, max: 52 });
  assert.equal(f.length, 4);
  assert.equal(f[1].when({}), false);
  assert.equal(f[1].when({ repeat_frequency: "daily" }), true);
  assert.equal(f[2].when({ repeat_frequency: "daily" }), false);
  assert.equal(f[2].when({ repeat_frequency: "weekly" }), true);
  const g = repeatFields({ max: 99 });
  assert.equal(g[1].when({}), true);
  assert.equal(g[1].max, 99);
});
