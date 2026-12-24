import assert from "node:assert/strict";
import { checkDate, isoToDisplay, maskDate } from "./dates.ts";

const now = new Date(2026, 10, 30);

assert.equal(maskDate("2"), "2");
assert.equal(maskDate("2503"), "25/03");
assert.equal(maskDate("25032026"), "25/03/2026");
assert.equal(maskDate("25/03/2026"), "25/03/2026", "typed slashes are kept in place");
assert.equal(maskDate("25a03"), "25/03", "letters never get in");
assert.equal(maskDate("250320261"), "25/03/2026", "no more than eight digits");
assert.equal(maskDate("1/3/2026"), "01/03/2026", "own slashes are read as day/month/year");
assert.equal(maskDate("25/0"), "25/0", "deleting back past a slash still works");

assert.deepEqual(checkDate("", { now }), { iso: null, error: null });
assert.deepEqual(checkDate("25/03/2026", { now }), { iso: "2026-03-25", error: null });
assert.equal(checkDate("29/02/2028", { now }).iso, "2028-02-29", "leap year");
assert.match(checkDate("29/02/2027", { now }).error, /28 days/);
assert.match(checkDate("31/04/2026", { now }).error, /30 days/);
assert.match(checkDate("10/13/2026", { now }).error, /01 to 12/);
assert.match(checkDate("00/01/2026", { now }).error, /31 days/);
assert.match(checkDate("01/01/1899", { now }).error, /1900 and 2036/);
assert.equal(checkDate("14/03/1885", { now, firstYear: 1000 }).iso, "1885-03-14", "people's dates reach back further");
assert.match(checkDate("14/03/0999", { now, firstYear: 1000 }).error, /1000 and 2036/);
assert.equal(checkDate("31/12/2036", { now }).iso, "2036-12-31", "ten years ahead is allowed");
assert.match(checkDate("01/01/2037", { now }).error, /1900 and 2036/);
assert.match(checkDate("25/03", { now }).error, /whole date/);
assert.match(checkDate("2a/03/2026", { now }).error, /numbers only/);
assert.match(checkDate("01/12/2026", { now, max: "2026-11-30" }).error, /after 30\/11\/2026/);
assert.match(checkDate("01/01/2020", { now, min: "2026-01-01" }).error, /before 01\/01\/2026/);

assert.equal(isoToDisplay("2026-03-25"), "25/03/2026");
assert.equal(isoToDisplay("25/03"), "25/03");

console.log("dates ok");
