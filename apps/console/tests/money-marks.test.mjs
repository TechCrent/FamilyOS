import test from "node:test";
import assert from "node:assert/strict";
import { encodeChoice, markProblem, marksFromChoice, marksLine, parseChoice, placeKey, SPLIT } from "../src/lib/moneyMarks.ts";

const shop = { id: "b1", kind: "business", name: "Shop" };
const house = { id: "p1", kind: "property", name: "House" };
const part = { id: "c1", kind: "part", name: "Part, House" };
const places = [shop, house, part];

test("nothing chosen sends no marks", () => {
  assert.equal(marksFromChoice(parseChoice(""), places), undefined);
  assert.equal(marksFromChoice(parseChoice("not json"), places), undefined);
  assert.equal(markProblem(parseChoice(""), places, "100"), null);
});

test("one place is all of it, with no amount", () => {
  const c = parseChoice(encodeChoice({ choice: placeKey(shop), amounts: {} }));
  assert.deepEqual(marksFromChoice(c, places), [{ target_type: "business", target_id: "b1", amount: null }]);
  assert.deepEqual(marksFromChoice({ choice: placeKey(part), amounts: {} }, places), [{ target_type: "part", target_id: "c1", amount: null }]);
  assert.equal(marksFromChoice({ choice: "business:gone", amounts: {} }, places), undefined, "a place that is not offered is never sent");
});

test("split sends only the places that have an amount", () => {
  const c = { choice: SPLIT, amounts: { [placeKey(shop)]: "60", [placeKey(house)]: "", [placeKey(part)]: "40.50" } };
  assert.deepEqual(marksFromChoice(c, places), [
    { target_type: "business", target_id: "b1", amount: "60" }, { target_type: "part", target_id: "c1", amount: "40.50" },
  ]);
  assert.equal(markProblem(c, places, "100.50"), null);
  assert.match(markProblem(c, places, "100"), /more than/);
  assert.match(markProblem({ choice: SPLIT, amounts: {} }, places, "100"), /amount/);
  assert.match(markProblem({ choice: SPLIT, amounts: { [placeKey(shop)]: "0" } }, places, "100"), /amount/);
});

test("a split adds up in pennies, not in floating point", () => {
  const c = { choice: SPLIT, amounts: { [placeKey(shop)]: "0.10", [placeKey(house)]: "0.20" } };
  assert.equal(markProblem(c, places, "0.30"), null);
});

test("its places read as names only, so no hidden amount is given away", () => {
  assert.equal(marksLine([]), "");
  assert.equal(marksLine(undefined), "");
  assert.equal(marksLine([{ target_type: "business", target_id: null, name: "a private business", amount: "5.00" }, { target_type: "property", target_id: "p1", name: "House", amount: null }]), "For: a private business, House");
  assert.ok(!/\d/.test(marksLine([{ target_type: "business", target_id: "b1", name: "Shop", amount: "500.00" }])));
});

test("a record partly for one place stays partly for it when its places are changed", async () => {
  const { choiceFromMarks, SPLIT } = await import("../src/lib/moneyMarks.ts");
  const places = [{ id: "1", kind: "business", name: "Shop" }];
  const mark = (amount) => [{ target_type: "business", target_id: "1", name: "Shop", amount }];
  assert.deepEqual(choiceFromMarks(mark("40.00"), places, "100.00"), { choice: SPLIT, amounts: { "business:1": "40.00" } });
  assert.deepEqual(choiceFromMarks(mark("100"), places, "100.00"), { choice: "business:1", amounts: {} });
});
