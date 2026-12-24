import assert from "node:assert/strict";
import { offerNow } from "./tourRule.ts";

const base = { seen: false, ready: true, path: "/", running: false, paused: false };
assert.equal(offerNow(base), true);
assert.equal(offerNow({ ...base, seen: true }), false, "once only");
assert.equal(offerNow({ ...base, ready: false }), false, "not while locked or unlinked");
assert.equal(offerNow({ ...base, path: "/settings" }), false, "Home only");
assert.equal(offerNow({ ...base, running: true }), false);
assert.equal(offerNow({ ...base, paused: true }), false, "never over the Paused screen");

console.log("tourOffer ok");
