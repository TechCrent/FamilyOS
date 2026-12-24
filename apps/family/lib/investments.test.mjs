import assert from "node:assert/strict";
import { checkNew, dueWords } from "./investments.ts";

const today = new Date(2026, 11, 1);
assert.equal(dueWords({ date: "2026-12-10", what: "payout", amount: "50" }, today), "Payout in 9 days");
assert.equal(dueWords({ date: "2026-12-01", what: "maturity", amount: null }, today), "Matures today");
assert.equal(dueWords({ date: "2026-12-02", what: "lock_in", amount: null }, today), "Lock-in ends tomorrow");
assert.equal(dueWords({ date: "2026-11-28", what: "payout", amount: null }, today), "Payout was due 3 days ago");
assert.equal(dueWords({ date: "2027-06-14", what: "maturity", amount: null }, today), "Matures 14 Jun 2027");
assert.equal(dueWords(null, today), "No date set");

const ok = { name: "T-bill", platform: "Databank", amount: "1000", investedOn: "2026-11-01", access: "maturity", maturityOn: "2027-05-01",
  firstPayoutOn: "", lockInUntil: "", returnKind: "percent_year", returnValue: "26", kind: "tbill", kindOther: "", investors: ["p1"] };
assert.equal(checkNew(ok), null);
assert.match(checkNew({ ...ok, maturityOn: "" }), /maturity/);
assert.match(checkNew({ ...ok, amount: "abc" }), /amount/);
assert.match(checkNew({ ...ok, investors: [] }), /Tag/);
assert.match(checkNew({ ...ok, kind: "other" }), /kind/);
assert.equal(checkNew({ ...ok, returnKind: "not_agreed", returnValue: "" }), null);

console.log("investments ok");
