import assert from "node:assert/strict";
import test from "node:test";
import { AM_PM, HOURS, MINUTES, fromClock, maskTime, toClock } from "./clock.ts";

const shown = (v) => { const c = toClock(v); return `${HOURS[c.hour]}:${MINUTES[c.minute]} ${AM_PM[c.half]}`; };

test("every minute of the day survives the clock", () => {
  for (let h = 0; h < 24; h += 1) for (let m = 0; m < 60; m += 1) {
    const v = `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
    assert.equal(fromClock(toClock(v)), v);
  }
});

test("midnight and noon read as people say them", () => {
  assert.equal(shown("00:05"), "12:05 AM");
  assert.equal(shown("12:00"), "12:00 PM");
  assert.equal(shown("19:15"), "7:15 PM");
});

test("with no time yet it starts at this hour", () => {
  assert.deepEqual(toClock("", new Date(2026, 0, 1, 14, 37)), { hour: 2, minute: 0, half: 1 });
});

test("the colon goes in as you type", () => {
  assert.deepEqual(["1", "19", "193", "1930", "19305", "7:3", "07:30", "19:"].map(maskTime), ["1", "19", "19:3", "19:30", "19:30", "07:3", "07:30", "19"]);
});
