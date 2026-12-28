import assert from "node:assert/strict";
import { inBucket, netWords, newKey } from "./debts.ts";

assert.equal(netWords("5.00"), "owed");
assert.equal(netWords("-5.00"), "owe");
assert.equal(netWords("0.00"), "even");
assert.notEqual(newKey(), newKey(), "each tap of Save has its own key");
assert.deepEqual(inBucket([{ id: "1", bucket: "open" }, { id: "2", bucket: "closed" }], "open").map((d) => d.id), ["1"]);
console.log("debts ok");
