import assert from "node:assert/strict";
import { byDay, dayKey, isTime, isoDate, monthGrid } from "./calendar.ts";

// November 2026 starts on a Sunday, so the Monday-first grid begins on 26 October.
const grid = monthGrid(new Date(2026, 10, 15));
assert.equal(grid.length, 42);
assert.equal(isoDate(grid[0]), "2026-10-26");
assert.equal(grid[0].getDay(), 1, "grid starts on a Monday");
assert.ok(grid.some((d) => isoDate(d) === "2026-11-30"));

// All-day events keep their calendar date whatever the time zone.
assert.equal(dayKey({ all_day: true, starts_at: "2026-11-24", ends_at: "2026-11-24" }), "2026-11-24");
// A repeating event's occurrence wins over the series start.
assert.equal(dayKey({ all_day: true, starts_at: "2026-11-01", occurrence_start: "2026-11-08", ends_at: "" }), "2026-11-08");

const grouped = byDay([
  { id: "b", all_day: false, starts_at: "2026-11-24T15:00:00", ends_at: "" },
  { id: "a", all_day: true, starts_at: "2026-11-24", ends_at: "" },
  { id: "c", all_day: false, starts_at: "2026-11-24T09:00:00", ends_at: "" },
]);
assert.deepEqual(grouped.get("2026-11-24").map((e) => e.id), ["a", "c", "b"], "all-day first, then by time");

assert.ok(isTime("09:30"));
assert.ok(isTime("23:59"));
assert.ok(!isTime("24:00"));
assert.ok(!isTime("9:30"));

console.log("calendar ok");
