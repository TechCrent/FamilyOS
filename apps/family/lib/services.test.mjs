import assert from "node:assert/strict";
import { canWithdraw, daysUntil, inDays, nextDate, shownReviews, sortSubscriptions } from "./services.ts";

const now = new Date(2026, 11, 26);
assert.equal(daysUntil("2026-12-26", now), 0);
assert.equal(daysUntil("2026-12-28", now), 2);
assert.equal(daysUntil("2026-12-20", now), -6);
assert.equal(daysUntil(null, now), null);
assert.equal(inDays(0), "today");
assert.equal(inDays(1), "tomorrow");
assert.equal(inDays(5), "in 5 days");

assert.deepEqual(nextDate({ renewal_on: "2027-01-10", trial_ends_on: "2026-12-30" }, now), { label: "Trial ends", date: "2026-12-30", days: 4 });
assert.equal(nextDate({ renewal_on: "2026-12-01", trial_ends_on: null }, now), null, "a date gone by needs nothing");

const a = { id: "a", name: "Zeta", renewal_on: "2027-03-01", trial_ends_on: null };
const b = { id: "b", name: "Alpha", renewal_on: "2026-12-31", trial_ends_on: null };
const c = { id: "c", name: "Beta", renewal_on: null, trial_ends_on: null };
assert.deepEqual(sortSubscriptions([a, c, b], now).map((s) => s.id), ["b", "a", "c"]);

assert.equal(canWithdraw({ status: "submitted", requester: "kofi" }, "kofi"), true);
assert.equal(canWithdraw({ status: "submitted", requester: "kofi" }, "esi"), false, "only who asked");
assert.equal(canWithdraw({ status: "decided", requester: "kofi" }, "kofi"), false);
assert.deepEqual(shownReviews([{ moderation: "visible", id: 1 }, { moderation: "hidden", id: 2 }]).map((r) => r.id), [1]);
console.log("services ok");
