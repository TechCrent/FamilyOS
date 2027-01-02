import assert from "node:assert/strict";
import { NO_MARKS, chooseOne, markKey, marksPayload, marksProblem, mayChangeMarks, offerMarks, pickFromRows, placeOptions, placesLine, setAmount, startPick, startSplit, togglePlace, withMarks } from "./marks.ts";

const farm = { id: "f1", kind: "business", name: "Farm" };
const house = { id: "h1", kind: "property", name: "House" };

assert.equal(offerMarks([]), false, "no places listed: the question is not asked");
assert.equal(offerMarks(undefined), false, "an older server lists nothing");
assert.equal(offerMarks([farm]), true);

assert.deepEqual(startPick("business:f1", [farm, house]), chooseOne("business:f1"), "the place it came from is preselected");
assert.deepEqual(startPick("deal:zzz", [farm]), NO_MARKS, "a place that is not a choice is ignored");
assert.deepEqual(startPick(null, [farm]), NO_MARKS);

// Nothing chosen: the key is left out.
assert.equal(marksPayload(NO_MARKS), null);
assert.deepEqual(withMarks({ a: 1 }, NO_MARKS), { a: 1 });
// One place = all of it.
assert.deepEqual(marksPayload(chooseOne("business:f1")), [{ target_type: "business", target_id: "f1", amount: null }]);
assert.deepEqual(withMarks({ a: 1 }, chooseOne("part:p9")).marks, [{ target_type: "part", target_id: "p9", amount: null }]);
// A split gives each its own amount.
let s = startSplit(chooseOne("business:f1"));
s = togglePlace(s, "property:h1");
s = setAmount(setAmount(s, "business:f1", "30"), "property:h1", "20.50");
assert.equal(marksProblem(s, "50.50"), null);
assert.deepEqual(marksPayload(s), [{ target_type: "business", target_id: "f1", amount: "30" }, { target_type: "property", target_id: "h1", amount: "20.50" }]);
assert.equal(marksProblem(s, "50"), "The places add up to more than the amount.");
assert.equal(marksProblem(setAmount(s, "property:h1", ""), "50"), "Write an amount for each place.");
assert.equal(marksProblem(setAmount(s, "property:h1", "0"), "50"), "Write an amount for each place.");
// A split with one place and no amount still means all of it.
assert.equal(marksProblem(startSplit(chooseOne("business:f1")), "50"), null);
assert.deepEqual(marksPayload(startSplit(chooseOne("business:f1"))), [{ target_type: "business", target_id: "f1", amount: null }]);
// Taking a place out takes its amount too.
const t = togglePlace(s, "property:h1");
assert.deepEqual(t.keys, ["business:f1"]);
assert.equal("property:h1" in t.amounts, false);
assert.equal(marksProblem(chooseOne("business:f1"), "1"), null);

// Reading back what a record has.
assert.deepEqual(pickFromRows([{ target_type: "business", target_id: "f1", name: "Farm", amount: "50.00" }], "50"), chooseOne("business:f1"));
const two = pickFromRows([{ target_type: "business", target_id: "f1", name: "Farm", amount: "30" }, { target_type: "property", target_id: "h1", name: "House", amount: "20" }], "50");
assert.equal(two.split, true);
assert.deepEqual(two.amounts, { "business:f1": "30", "property:h1": "20" });
assert.deepEqual(pickFromRows([], "50"), NO_MARKS);

// A place this person can't see: it is named, and the record's places are not changed from here.
const hidden = [{ target_type: "business", target_id: null, name: "a private business", amount: "5" }];
assert.equal(mayChangeMarks(true, hidden), false);
assert.equal(mayChangeMarks(false, []), false, "only the server's can_change");
assert.equal(mayChangeMarks(true, []), true);
assert.equal(placesLine([...hidden, { target_type: "property", target_id: "h1", name: "House", amount: "5" }]), "a private business, House");

assert.deepEqual(placeOptions([farm, house]), [{ id: "business:f1", label: "Farm" }, { id: "property:h1", label: "House" }]);
assert.equal(placeOptions([farm, { id: "h2", kind: "property", name: "Farm" }])[1].label, "Farm (property)", "the same name twice gets its kind");
assert.equal(markKey(farm), "business:f1");
console.log("marks ok");
