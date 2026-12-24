import assert from "node:assert/strict";
import { isQuiet, noteTouch, QUIET_AFTER_MS } from "./touchActivity.ts";

assert.equal(isQuiet(1_000_000), true, "nothing touched yet: a load by itself is quiet");
noteTouch(1_000_000);
assert.equal(isQuiet(1_000_000 + 1000), false, "just touched: the person is using the app");
assert.equal(isQuiet(1_000_000 + QUIET_AFTER_MS + 1), true, "no touch for a while: a refresh is quiet");
console.log("touchActivity ok");
