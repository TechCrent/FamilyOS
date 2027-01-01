import assert from "node:assert/strict";
import test from "node:test";
import { fundShares, hideFigures, perCurrency } from "../src/lib/fundsTotals.ts";

const fmt = (a, c) => `${c} ${a}`;
test("perCurrency lists each currency and skips zeros", () => {
  assert.equal(perCurrency([{ currency: "GHS", amount: "10" }, { currency: "USD", amount: "0.00" }, { currency: "EUR", amount: "5" }], fmt), "GHS 10 · EUR 5");
  assert.equal(perCurrency([], fmt), "None");
  assert.equal(perCurrency([{ currency: "GHS", amount: "0" }], fmt), "None");
});
test("hideFigures keeps the currency and leaves None", () => {
  assert.equal(hideFigures("GHS 1,250.00 · USD 5.00"), "GHS ***** · USD *****");
  assert.equal(hideFigures("None"), "None");
});
test("fundShares splits one currency and refuses mixed or negative", () => {
  const g = (group, held, currency = "GHS") => ({ group, currencies: [{ currency, held }] });
  const s = fundShares([g("funds", "75"), g("personal", "25")]);
  assert.deepEqual(s.map((x) => x.share), [0.75, 0.25]);
  assert.deepEqual(fundShares([g("funds", "75"), g("personal", "25", "USD")]), []);
  assert.deepEqual(fundShares([g("funds", "75"), g("personal", "-5")]), []);
});
