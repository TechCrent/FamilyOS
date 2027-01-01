import assert from "node:assert/strict";
import test from "node:test";
import { blurHides, hidesLater, isMoneyPath, maskFigures, PICKER_MS } from "../src/lib/moneyPages.ts";

test("money pages are the six sections and what is under them", () => {
  for (const p of ["finance", "deals", "business", "property", "stays", "workers"]) {
    assert.equal(isMoneyPath(`/command-centre/${p}`), true);
    assert.equal(isMoneyPath(`/command-centre/${p}/`), true);
    assert.equal(isMoneyPath(`/command-centre/${p}?id=1`), true);
    assert.equal(isMoneyPath(`/command-centre/${p}/x`), true);
  }
});
test("other pages are not money pages", () => {
  for (const p of ["/command-centre", "/command-centre/tasks", "/command-centre/finance-x", "/command-centre/dealsx", "/finance", "", null, undefined]) assert.equal(isMoneyPath(p), false);
});
test("focus going into a frame or a picker input does not hide, anything else does", () => {
  assert.equal(blurHides({ tagName: "IFRAME" }), false);
  assert.equal(blurHides({ tagName: "INPUT", type: "file" }), false);
  assert.equal(blurHides({ tagName: "INPUT", type: "date" }), false);
  assert.equal(blurHides({ tagName: "INPUT", type: "text" }), true);
  assert.equal(blurHides({ tagName: "BODY" }), true);
  assert.equal(blurHides(null), true);
});

test("a frame hides them once the window itself is left, a picker after a minute", () => {
  assert.equal(hidesLater({ inFrame: true, windowFocused: true, awayMs: 600_000 }), false);
  assert.equal(hidesLater({ inFrame: true, windowFocused: false, awayMs: 2000 }), true);
  assert.equal(hidesLater({ inFrame: false, windowFocused: false, awayMs: 2000 }), false);
  assert.equal(hidesLater({ inFrame: false, windowFocused: false, awayMs: PICKER_MS }), true);
});

test("amounts inside a sentence are hidden, a rate is not", () => {
  assert.equal(maskFigures("LN-1: repaid GHS 1,500.00 (interest 449.75) at 24.00%"), "LN-1: repaid GHS ***** (interest *****) at 24.00%");
});
