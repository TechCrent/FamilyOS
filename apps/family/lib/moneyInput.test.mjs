import assert from "node:assert/strict";
import { inferCaret, cleanMoney, groupMoney, displayMoney, editMoney, moneyNumber } from "./moneyInput.ts";

assert.equal(cleanMoney("GHS 1,234.5"), "1234.5");
assert.equal(cleanMoney(".5"), "0.5");
assert.equal(cleanMoney("1.2.3"), "1.23");
assert.equal(cleanMoney("12.3456"), "12.34");
assert.equal(cleanMoney("12.3456", 4), "12.3456");
assert.equal(cleanMoney("007"), "7");
assert.equal(cleanMoney("0"), "0");
assert.equal(cleanMoney("5."), "5.");
assert.equal(cleanMoney("abc"), "");
assert.equal(cleanMoney("12.5", 0), "12");
assert.equal(groupMoney("1234567.5"), "1,234,567.5");
assert.equal(groupMoney("999"), "999");
assert.equal(groupMoney("1000"), "1,000");
assert.equal(displayMoney("1234.50"), "1,234.50");
assert.equal(displayMoney(null), "");
assert.equal(displayMoney(1500), "1,500");

// typing 1,234 then a 5 at the end
let r = editMoney("1,234", "1,2345", 6);
assert.deepEqual(r, { plain: "12345", display: "12,345", caret: 6 });
// typing in the middle: "1,234" -> insert 9 after the 1
r = editMoney("1,234", "19,234", 2);
assert.equal(r.display, "19,234");
assert.equal(r.caret, 2);
// grouping appears as digits grow
r = editMoney("999", "9999", 4);
assert.equal(r.display, "9,999");
assert.equal(r.caret, 5);
// backspace over a comma removes the digit before it
r = editMoney("1,234", "1234", 1);
assert.equal(r.plain, "234");
assert.equal(r.display, "234");
assert.equal(r.caret, 0);
// normal backspace on a digit
r = editMoney("1,234", "1,23", 4);
assert.equal(r.display, "123");
assert.equal(r.caret, 3);
// paste
r = editMoney("", "GHS 1,234.5", 11);
assert.deepEqual(r, { plain: "1234.5", display: "1,234.5", caret: 7 });
// leading dot
r = editMoney("", ".", 1);
assert.deepEqual(r, { plain: "0.", display: "0.", caret: 2 });
r = editMoney("0.", "0.7", 3);
assert.equal(r.plain, "0.7");
// third decimal refused
r = editMoney("1.25", "1.255", 5);
assert.equal(r.plain, "1.25");
// clear
r = editMoney("5", "", 0);
assert.equal(r.plain, "");
assert.equal(moneyNumber("1,234.50"), 1234.5);
assert.equal(moneyNumber(""), null);
assert.equal(inferCaret("1,234", "1234"), 1);
assert.equal(inferCaret("1,234", "1,2345"), 6);
assert.equal(inferCaret("1,234", "19,234"), 2);
assert.equal(inferCaret("", "GHS 1,234.5"), 11);
assert.equal(cleanMoney("-1,234.5"), "-1234.5");
assert.equal(displayMoney("-1234.50"), "-1,234.50");
assert.equal(moneyNumber("-50"), -50);
assert.equal(moneyNumber("-"), null);
r = editMoney("-123", "-1234", 5);
assert.deepEqual([r.plain, r.display, r.caret], ["-1234", "-1,234", 6]);
console.log("moneyInput ok");
