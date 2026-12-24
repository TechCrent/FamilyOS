import assert from "node:assert/strict";
import { usageView } from "./usageView.ts";

const base = { month: { used_percent: 40, refreshes: "2026-01-01" }, day: { used: 3, limit: 20, refreshes_at: null }, later: [] };
assert.deepEqual(usageView(base), { monthPercent: 40, dayPercent: 15, line: "17 questions left today", low: false });
assert.equal(usageView({ ...base, day: { used: 19, limit: 20, refreshes_at: null } }).line, "1 question left today");
const out = usageView({ ...base, day: { used: 20, limit: 20, refreshes_at: null } });
assert.equal(out.line, "No questions left for now");
assert.equal(out.low, true);
assert.equal(usageView({ ...base, month: { used_percent: 95, refreshes: "x" } }).low, true);
assert.equal(usageView({ ...base, day: { used: 5, limit: 0, refreshes_at: null } }).dayPercent, 0);
assert.equal(usageView({ ...base, month: { used_percent: 140, refreshes: "x" } }).monthPercent, 100);
console.log("usageView ok");
