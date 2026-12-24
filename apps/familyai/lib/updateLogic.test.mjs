import assert from "node:assert/strict";
import { ASK_AGAIN_MS, dueToAsk, failedText, megabytes, mustCheckAgain, percentOf } from "./updateLogic.ts";

assert.equal(megabytes(68265102), "65 MB");
assert.equal(megabytes(10), "1 MB");
assert.equal(percentOf(50, 200), 25);
assert.equal(percentOf(199, 200), 99); // never says 100 before it is all here
assert.equal(percentOf(5, 0), 0);
assert.equal(percentOf(500, 200), 100);

const now = 1_800_000_000_000;
assert.equal(dueToAsk(null, now), true); // just opened
assert.equal(dueToAsk(now - 1000, now), false);
assert.equal(dueToAsk(now - ASK_AGAIN_MS, now), true);
assert.equal(dueToAsk(now + 1000, now), true);

assert.match(failedText("space"), /space/);
assert.equal(failedText("something new"), failedText("network"));
assert.equal(mustCheckAgain("gone"), true);
assert.equal(mustCheckAgain("network"), false);
console.log("updates ok");
