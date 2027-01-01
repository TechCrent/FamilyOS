import assert from "node:assert/strict";
import { confirmDefaults, confirmPayload, confirmProblem, declineProblem, isDuplicate, mayOfferSend, mayOfferSetUp, placeValue, sendablePlaces, sendPayload, sendProblem, sentOrder, setUpPlaces, subCan, submissionAmount, submissionsOf, submissionTitle, submissionTone } from "./submissions.ts";

const places = [
  { kind: "business", id: "b1", name: "Farm", has_book: true, can_set_up: false },
  { kind: "property", id: "p1", name: "House", has_book: false, can_set_up: true },
  { kind: "deal", id: "d1", name: "Land", has_book: false, can_set_up: false },
];
assert.deepEqual(sendablePlaces(places).map((p) => p.id), ["b1"]);
assert.deepEqual(setUpPlaces(places).map((p) => p.id), ["p1"], "set up only when the server says can_set_up");
assert.equal(mayOfferSetUp(places, "property", "p1"), true);
assert.equal(mayOfferSetUp(places, "deal", "d1"), false);
assert.equal(mayOfferSetUp(undefined, "property", "p1"), false);
assert.equal(mayOfferSend(places, "business", "b1", false), true, "may send, does not record");
assert.equal(mayOfferSend(places, "business", "b1", true), false, "whoever records in the book needn't send");
assert.equal(mayOfferSend(places, "property", "p1", false), false, "no book yet");

// Colour and sign.
const s = (status, direction, amount = "40") => ({ status, direction, amount, currency: "GHS" });
assert.equal(submissionTone(s("recorded", "in")), "in");
assert.equal(submissionTone(s("recorded", "out")), "out");
assert.equal(submissionTone(s("waiting", "in")), "expected");
assert.equal(submissionTone(s("declined", "out")), "move");
assert.equal(submissionTone(s("withdrawn", "in")), "move");
assert.equal(submissionAmount(s("recorded", "in")), "+GHS 40.00");
assert.equal(submissionAmount(s("recorded", "out", "1234.5")), "\u2212GHS 1,234.50");
assert.equal(submissionAmount(s("declined", "out")), "GHS 40.00", "refused: no sign");
assert.equal(submissionAmount(s("waiting", "in", null)), "Hidden", "never 0");
// A title never gives the amount away.
const row = { direction: "out", description: "", place: { kind: "business", id: "b1", name: "Farm" } };
assert.equal(submissionTitle(row), "Money out for Farm");

assert.deepEqual(sentOrder([{ status: "recorded", id: "1" }, { status: "waiting", id: "2" }]).map((x) => x.id), ["2", "1"]);

// The send sheet.
const form = { place: "business:b1", direction: "in", amount: "120.50", date: "2026-12-28", description: "Sold maize" };
assert.equal(sendProblem(form), null);
assert.equal(sendProblem({ ...form, place: "" }), "Choose the place.");
assert.equal(sendProblem({ ...form, direction: "" }), "Say if the money came in or went out.");
assert.match(sendProblem({ ...form, amount: "0" }), /amount/);
assert.match(sendProblem({ ...form, amount: "12,5" }), /amount/);
assert.equal(sendProblem({ ...form, description: " " }), "Say what it was for.");
assert.deepEqual(sendPayload(form), { target_type: "business", target_id: "b1", direction: "in", amount: "120.50", date: "2026-12-28", description: "Sold maize" });
assert.equal(placeValue({ kind: "deal", id: "x" }), "deal:x");

// Confirming: both preselected when there is only one.
const one = { accounts: [{ id: "a1", name: "Bank", currency: "GHS" }], categories: [{ id: "c1", name: "Sales" }] };
assert.deepEqual(confirmDefaults(one), { account_id: "a1", category_id: "c1" });
const many = { accounts: [{ id: "a1" }, { id: "a2" }], categories: [{ id: "c1" }, { id: "c2" }], category_id: "c2" };
assert.deepEqual(confirmDefaults(many), { account_id: "", category_id: "c2" }, "the sender's category is kept");
assert.deepEqual(confirmDefaults({}), { account_id: "", category_id: "" });
assert.equal(confirmProblem({ account_id: "", category_id: "c1" }, one), "Choose the account.");
assert.equal(confirmProblem({ account_id: "a1", category_id: "" }, one), "Choose the category.");
assert.equal(confirmProblem({ account_id: "a1", category_id: "" }, {}), null, "no categories to choose from");
assert.deepEqual(confirmPayload({ account_id: "a1", category_id: "c1" }, false), { account_id: "a1", category_id: "c1" });
assert.deepEqual(confirmPayload({ account_id: "a1", category_id: "" }, true), { account_id: "a1", allow_duplicate: true });
assert.equal(isDuplicate({ code: "possible_duplicate" }), true);
assert.equal(isDuplicate(new Error("x")), false);
assert.equal(isDuplicate(null), false);
assert.equal(declineProblem("  "), "Say why it isn't to be recorded.");
assert.equal(declineProblem("Wrong day"), null);

// Buttons come from the server only.
assert.equal(subCan({ can: { withdraw: true } }, "withdraw"), true);
assert.equal(subCan({ can: { withdraw: true } }, "confirm"), false);
assert.equal(subCan({}, "withdraw"), false, "an older server: nothing offered");

// An older server sends neither key.
assert.deepEqual(submissionsOf({}), { toConfirm: [], sent: [] });
assert.deepEqual(submissionsOf(null), { toConfirm: [], sent: [] });
console.log("submissions ok");
