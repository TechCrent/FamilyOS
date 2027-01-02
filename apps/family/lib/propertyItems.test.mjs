import assert from "node:assert/strict";
import { EMPTY_ITEM, checkRows, checkWords, itemForm, itemMeta, itemPayload, itemProblem, itemTitle, itemsPage, itemsQuery, keepKinds, quantityProblem, templateRows, templateText, templateWords } from "./propertyItems.ts";

const bed = {
  id: "i1", name: "Bed", category: "bedding", quantity: 3, condition: "good", code: "", component: { id: "r1", name: "Room 1" },
  owner: { kind: "property", label: "Goes with the property", business_id: null, household_id: null, person_id: null },
  appliance_id: null, bought_on: null, warranty_until: null, notes: "", gone_on: null, gone_reason: "", value_shown: false, can: {},
};
assert.equal(itemsQuery({ part: null, q: "", condition: "", gone: false }, 1), "?page=1");
assert.equal(itemsQuery({ part: "r1", q: " big bed ", condition: "broken", gone: true }, 2), "?page=2&component=r1&inside=1&q=big%20bed&condition=broken&gone=1");
assert.equal(itemsPage({ items: [bed], total: 21, page: 3, page_size: 10 }).pages, 3);
assert.equal(itemTitle(bed), "3 × Bed");
assert.equal(itemMeta(bed, "r1"), "");
assert.equal(itemMeta(bed, null), "Room 1");
assert.equal(itemMeta({ ...bed, component: null, condition: "broken", owner: { ...bed.owner, kind: "other", label: "Kwame" } }, null), "Not in a room · Broken · Kwame");
assert.equal(quantityProblem("2", 3), null);
assert.equal(quantityProblem("4", 3), "There are only 3 here.");
assert.ok(quantityProblem("0") && quantityProblem("1.5") && quantityProblem(""));

assert.equal(itemProblem(EMPTY_ITEM), "Name it.");
assert.equal(itemProblem({ ...EMPTY_ITEM, name: "Sofa", owner: "other" }), "Say whose it is.");
assert.deepEqual(itemPayload(itemForm(bed), bed), {}, "nothing changed, nothing sent");
assert.deepEqual(itemPayload({ ...itemForm(bed), condition: "worn" }, bed), { condition: "worn" }, "never sends the hidden value or the owner");
assert.deepEqual(itemPayload({ ...itemForm(bed), owner: "person" }, bed), { owner_kind: "person" });

const t = templateRows("2 Bed\nLamp\n\n4x Towel");
assert.deepEqual(t.rows.map((r) => [r.quantity, r.name]), [[2, "Bed"], [1, "Lamp"], [4, "Towel"]]);
assert.equal(t.problem, null);
assert.ok(templateRows(" ").problem && templateRows("0 Bed").problem);
assert.equal(templateWords(t.rows), "2 Bed, Lamp, 4 Towel");
assert.deepEqual(templateRows(templateText(t.rows)).rows, t.rows);
assert.equal(keepKinds(t.rows, [{ name: "bed", category: "bedding", quantity: 1 }])[0].category, "bedding");
assert.deepEqual(checkRows({ a: "good", b: "missing" }), [{ item_id: "a", found: true, condition: "good" }, { item_id: "b", found: false }]);
assert.equal(checkWords({ problems: 0 }), "Everything fine");
console.log("propertyItems ok");
