import assert from "node:assert/strict";
import test from "node:test";
import { USUAL, USUAL_DAYS, beforeLabel, choices, said, toggled } from "./reminderTimes.ts";
import { directionsTo } from "./directions.ts";

test("the usual times read as people say them", () => {
  assert.equal(said(USUAL), "1 day before, 2 hours before, 10 minutes before, at the time");
  assert.equal(said(USUAL_DAYS, true), "1 day before, that morning");
  assert.equal(said([]), "None");
  assert.deepEqual([10080, 60, 90, 1].map((m) => beforeLabel(m)), ["1 week before", "1 hour before", "90 minutes before", "1 minute before"]);
});

test("a time chosen elsewhere stays a choice, and choosing toggles", () => {
  assert.ok(choices([45]).includes(45));
  assert.deepEqual(toggled([120, 0], 10), [120, 10, 0]);
  assert.deepEqual(toggled([120, 10, 0], 10), [120, 0]);
});

test("a place goes into the address whole", () => {
  assert.equal(directionsTo(" Kofi & Sons, Hill Road "), "geo:0,0?q=Kofi%20%26%20Sons%2C%20Hill%20Road");
});
