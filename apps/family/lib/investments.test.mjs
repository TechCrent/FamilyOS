import assert from "node:assert/strict";
import { partsLeft, partsPayload, partsProblem, splitEqually, addDays, addMonths, billFigures, bondFigures, checkNew, dueWords, frequencyWords, firstCouponDate, workingLine } from "./investments.ts";

const today = new Date(2026, 11, 1);
assert.equal(dueWords({ date: "2026-12-10", what: "payout", amount: "50" }, today), "Payout in 9 days");
assert.equal(dueWords({ date: "2026-12-01", what: "maturity", amount: null }, today), "Matures today");
assert.equal(dueWords({ date: "2026-12-02", what: "lock_in", amount: null }, today), "Lock-in ends tomorrow");
assert.equal(dueWords({ date: "2026-11-28", what: "payout", amount: null }, today), "Payout was due 3 days ago");
assert.equal(dueWords({ date: "2027-06-14", what: "maturity", amount: null }, today), "Matures 14 Jun 2027");
assert.equal(dueWords(null, today), "No date set");

assert.equal(frequencyWords("half_yearly"), "Half-yearly");
assert.equal(frequencyWords(""), "Once");
const ok = { name: "T-bill", platform: "Databank", amount: "1000", investedOn: "2026-11-01", access: "maturity", maturityOn: "2027-05-01",
  firstPayoutOn: "", lockInUntil: "", returnKind: "percent_year", returnValue: "26", kind: "tbill", kindOther: "", investors: ["p1"] };
assert.equal(checkNew(ok), null);
assert.match(checkNew({ ...ok, maturityOn: "" }), /maturity/);
assert.match(checkNew({ ...ok, amount: "abc" }), /amount/);
assert.match(checkNew({ ...ok, investors: [] }), /Tag/);
assert.match(checkNew({ ...ok, kind: "other" }), /kind/);
assert.equal(checkNew({ ...ok, returnKind: "not_agreed", returnValue: "" }), null);

// The same numbers as the server tests (finance/tests/test_investments_bills_bonds.py).
const bill = billFigures(300000, 7.5, "2026-01-01", addDays("2026-01-01", 182));
assert.deepEqual(bill, { maturityAmount: 311219.18, interest: 11219.18, days: 182 });
assert.equal(workingLine(7.5, 182, 11219.18, (n) => n.toFixed(2)), "7.5% a year for 182 days = 11219.18");
assert.equal(billFigures(1000, 20, "2026-01-01", "2027-01-01").maturityAmount, 1200);
assert.equal(billFigures(1000, 20, "2026-07-01", "2027-01-01").maturityAmount < 1200, true);
assert.equal(billFigures(1000, 20, "2026-01-01", "2026-01-01"), null);
assert.equal(addMonths("2026-01-31", 1), "2026-02-28");
assert.equal(firstCouponDate("2026-01-01", "half_yearly", "2028-01-01"), "2026-07-01");
const bond = bondFigures(10000, 9500, 20, "half_yearly", "2026-01-01", null, "2028-01-01");
assert.equal(bond.schedule.length, 4);
delete bond.schedule; delete bond.lastPayment;
assert.deepEqual(bond, { coupon: 1000, payments: 4, totalInterest: 4000, maturityAmount: 10000, totalBack: 14000, gain: 4500 });
assert.equal(bondFigures(10000, 10400, 20, "half_yearly", "2026-01-01", null, "2028-01-01").gain, 3600);

const billForm = { ...ok, kind: "tbill", returnValue: "7.5", startOn: "2026-11-05" };
assert.equal(checkNew(billForm), null);
assert.match(checkNew({ ...billForm, returnValue: "" }), /interest rate/);
assert.match(checkNew({ ...billForm, maturityOn: "2026-11-02" }), /before/);

assert.deepEqual(splitEqually(2, "percent", 0), ["50", "50"]);
assert.deepEqual(splitEqually(3, "percent", 0), ["33.33", "33.33", "33.34"]);
assert.deepEqual(splitEqually(3, "amount", 1000), ["333.33", "333.33", "333.34"]);
assert.equal(partsLeft("amount", ["600", ""], 1000), 400);
assert.equal(partsLeft("percent", ["70", "40"], 0), -10);
assert.equal(partsProblem("percent", ["", ""], 0), null);
assert.match(partsProblem("percent", ["70", ""], 0), /Give everyone/);
assert.match(partsProblem("amount", ["600", "300"], 1000), /100 is still left/);
assert.equal(partsProblem("amount", ["600.00", "400"], 1000), null);
assert.deepEqual(partsPayload(["a", "b"], "percent", ["", ""]), [{ person_id: "a", amount: "", share: "" }, { person_id: "b", amount: "", share: "" }]);

console.log("investments ok");

// The shared table of cases (also read by the server tests): the same figures to the cent.
import { readFileSync } from "node:fs";
const CASES = JSON.parse(readFileSync(new URL("../../../backend/apps/departments/finance/tests/investment_cases.json", import.meta.url), "utf8"));
for (const c of CASES.bills) {
  const f = billFigures(Number(c.principal), Number(c.rate), c.start, c.maturity);
  assert.equal(f.maturityAmount.toFixed(2), c.maturity_amount, JSON.stringify(c));
  assert.equal(f.interest.toFixed(2), c.interest, JSON.stringify(c));
}
for (const c of CASES.bonds) {
  const f = bondFigures(Number(c.face), Number(c.price), Number(c.rate), c.frequency, c.start, c.first, c.maturity, c.events.map(([date, change]) => ({ date, change: Number(change) })));
  assert.deepEqual(f.schedule.map((p) => [p.date, p.amount.toFixed(2), p.full]), c.schedule, c.name);
  assert.equal(f.payments, c.schedule.length);
  for (const [k, j] of [["totalInterest", "total_interest"], ["maturityAmount", "maturity_amount"], ["totalBack", "total_back"], ["gain", "gain"]]) assert.equal(f[k].toFixed(2), c[j], `${k} ${JSON.stringify(c)}`);
}
console.log("shared cases ok");
