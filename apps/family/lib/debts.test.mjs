import assert from "node:assert/strict";
import { equalSplit, exactGap, fromCents, inBucket, netWords, newKey, toCents } from "./debts.ts";

assert.equal(toCents("12.3"), 1230);
assert.equal(toCents("0.07"), 7);
assert.equal(toCents("abc"), 0);
assert.equal(toCents("1,000"), 0, "commas are taken off before the sum, never inside it");
assert.equal(fromCents(1234), "12.34");
assert.equal(fromCents(5), "0.05");

// 100.00 between three, the payer one of them: two pay 33.33, the payer keeps 33.34
assert.deepEqual(equalSplit("100", 3, true), { each: "33.33", payer: "33.34" });
// the payer is not one of the three: the 1 cent left over is still the payer's
assert.deepEqual(equalSplit("100", 3, false), { each: "33.33", payer: "0.01" });
assert.deepEqual(equalSplit("90", 3, true), { each: "30.00", payer: "30.00" });
assert.deepEqual(equalSplit("0.10", 2, true), { each: "0.05", payer: "0.05" });
assert.equal(equalSplit("0.01", 2, true), null, "too little to share");
assert.equal(equalSplit("", 2, true), null);
assert.equal(equalSplit("10", 0, true), null);

// every split adds up to the total
for (const [total, n, payer] of [["100", 3, true], ["100", 7, false], ["0.99", 4, true], ["1234.56", 11, true]]) {
  const r = equalSplit(total, n, payer);
  const sum = toCents(r.each) * (n - (payer ? 1 : 0)) + toCents(r.payer);
  assert.equal(sum, toCents(total), `${total} / ${n}`);
}

assert.equal(exactGap("100", ["60", "40"]), 0);
assert.equal(exactGap("100", ["60", "30.50"]), 950);
assert.equal(exactGap("100", ["60", "50"]), -1000);
assert.equal(netWords("5.00"), "owed");
assert.equal(netWords("-5.00"), "owe");
assert.equal(netWords("0.00"), "even");
assert.notEqual(newKey(), newKey(), "each tap of Save has its own key");
assert.deepEqual(inBucket([{ id: "1", bucket: "open" }, { id: "2", bucket: "closed" }], "open").map((d) => d.id), ["1"]);
console.log("debts ok");
