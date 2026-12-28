import assert from "node:assert/strict";
import { addDays, billFigures, bondFigures, workingLine } from "./investmentFigures.ts";

// The same numbers as the server tests (finance/tests/test_investments_bills_bonds.py).
assert.deepEqual(billFigures(300000, 7.5, "2026-01-01", addDays("2026-01-01", 182)), { maturityAmount: 311219.18, interest: 11219.18, days: 182 });
assert.equal(workingLine(7.5, 182, 11219.18, (n) => n.toFixed(2)), "7.5% a year for 182 days = 11219.18");
assert.equal(billFigures(1000, 20, "2026-01-01", "2027-01-01").maturityAmount, 1200);
{ const { schedule, lastPayment, ...rest } = bondFigures(10000, 9500, 20, "half_yearly", "2026-01-01", null, "2028-01-01"); assert.equal(schedule.length, 4);
  assert.deepEqual(rest,
  { coupon: 1000, payments: 4, totalInterest: 4000, maturityAmount: 10000, totalBack: 14000, gain: 4500 }); }
console.log("investment figures ok");

// The shared table of cases (also read by the server tests): the same figures to the cent.
import { readFileSync } from "node:fs";
const CASES = JSON.parse(readFileSync(new URL("../../../../../../backend/apps/departments/finance/tests/investment_cases.json", import.meta.url), "utf8"));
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
