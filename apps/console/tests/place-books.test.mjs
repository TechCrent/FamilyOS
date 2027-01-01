import test from "node:test";
import assert from "node:assert/strict";
import { bookOptionLabel, isPlaceBook, placeBookView, usedByLine } from "../src/lib/placeBooks.ts";

test("a shared book says so", () => {
  assert.equal(usedByLine(0), "");
  assert.equal(usedByLine(undefined), "");
  assert.equal(usedByLine(1), "Also used by 1 place");
  assert.equal(usedByLine(3), "Also used by 3 places");
  assert.equal(bookOptionLabel({ name: "Main", currency: "GHS", used_by_places: 2 }), "Main (GHS) \u00b7 Also used by 2 places");
  assert.equal(bookOptionLabel({ name: "Main", currency: "GHS" }), "Main (GHS)");
});

test("a business's or property's book never offers approving, keeping or setting up to the console", () => {
  assert.equal(isPlaceBook({ entity_type: "business" }), true);
  assert.equal(isPlaceBook({ entity_type: "family_fund", group: "properties" }), true);
  assert.equal(isPlaceBook({ entity_type: "family_fund", group: "funds" }), false);
  const e = { entity_type: "property", access: { summary: true, view: true, manage: true, approve: true, owner: false, via_emergency: false, keeper: true } };
  const v = placeBookView(e);
  assert.equal(v.access.approve, false);
  assert.equal(v.access.keeper, false);
  assert.equal(v.access.manage, true, "it still records");
  assert.equal(e.access.approve, true, "the original is not changed");
  assert.equal(placeBookView({ entity_type: "family_fund", access: e.access }).access.approve, true);
});
