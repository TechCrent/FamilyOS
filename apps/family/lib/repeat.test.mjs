import assert from "node:assert/strict";
import { chooseOften, NO_REPEAT, repeatBody, repeatProblem, repeatSaid, weekdayOf } from "./repeat.ts";

const WED = "2026-12-30";
assert.equal(weekdayOf(WED), 2, "0 is Monday");
assert.equal(weekdayOf("2027-01-03"), 6);
assert.equal(weekdayOf(""), null);

const weekly = chooseOften(NO_REPEAT, "weekly", WED);
assert.deepEqual(weekly.weekdays, [2], "starts on the first day's own weekday");
assert.deepEqual(chooseOften({ ...weekly, weekdays: [0, 4] }, "weekly", WED).weekdays, [0, 4], "kept once chosen");
assert.deepEqual(chooseOften(weekly, "monthly", WED).weekdays, [], "only a week has weekdays");

assert.equal(repeatProblem(NO_REPEAT, ""), null);
assert.equal(repeatProblem({ ...weekly, interval: "0" }, WED), "Repeat every 1 to 52 weeks.");
assert.equal(repeatProblem({ ...weekly, interval: "" }, WED), "Repeat every 1 to 52 weeks.");
assert.equal(repeatProblem({ ...weekly, interval: "60" }, WED, 99), null);
assert.equal(repeatProblem({ ...weekly, until: "2026-12-29" }, WED), "The last day comes before the first.");
assert.equal(repeatProblem({ ...weekly, until: WED }, WED), null, "the first day can be the last");

assert.equal(repeatBody(NO_REPEAT), undefined);
assert.deepEqual(repeatBody({ frequency: "weekly", interval: "2", weekdays: [0, 2], until: "" }), { frequency: "weekly", interval: 2, weekdays: [0, 2], until: null });
assert.deepEqual(repeatBody({ frequency: "daily", interval: "1", weekdays: [1], until: "2027-01-05" }), { frequency: "daily", interval: 1, weekdays: [], until: "2027-01-05" });

assert.equal(repeatSaid(null), null);
assert.equal(repeatSaid({ frequency: "weekly", interval: 2, weekdays: [0, 2], until: null }), "Every 2 weeks on Mon, Wed");
assert.equal(repeatSaid({ frequency: "monthly", interval: 1, until: null }), "Every month", "an older server sends no weekdays");
assert.match(repeatSaid({ frequency: "daily", interval: 1, weekdays: [], until: "2027-03-03" }), /^Every day, until .*2027$/);
