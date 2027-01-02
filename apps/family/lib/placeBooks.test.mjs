import assert from "node:assert/strict";
import { ACCOUNT_TYPES, SHARED_BOOK_LINE, bookChoiceLabel, booksToUseQuery, emptySetUp, levelWords, mayShare, peopleToPick, setUpFields, setUpPayload, setUpProblem, shareChoices, sharePayload, usedByWords } from "./placeBooks.ts";

const full = { ...emptySetUp("Farm book", "ghs"), account_name: " Main ", account_type: "bank", keeper_id: "k1", approver_id: "a1" };

// What the sheet asks.
assert.deepEqual(setUpFields("business", false), { keeper: true, approver: true, currency: true });
assert.deepEqual(setUpFields("business", true), { keeper: false, approver: false, currency: true }, "a private place has no keeper or approver");
assert.deepEqual(setUpFields("deal", false), { keeper: true, approver: true, currency: false }, "a deal's currency is fixed");

// What is sent.
assert.deepEqual(setUpPayload(full, "business", false), { account_name: "Main", account_type: "bank", name: "Farm book", currency: "GHS", keeper_id: "k1", approver_id: "a1" });
assert.deepEqual(setUpPayload(full, "business", true), { account_name: "Main", account_type: "bank", name: "Farm book", currency: "GHS" }, "never a keeper or approver for a private place");
assert.equal("currency" in setUpPayload(full, "deal", false), false);
assert.deepEqual(setUpPayload({ ...full, provider_id: "p1", provider_name: "GCB" }, "business", true), { account_name: "Main", account_type: "bank", name: "Farm book", currency: "GHS", provider_id: "p1", institution_name: "GCB" }, "the bank chosen from the list goes with the book");
assert.equal("provider_id" in setUpPayload({ ...full, account_type: "cash", provider_id: "p1" }, "business", true), false, "cash has no bank");
assert.deepEqual(setUpPayload({ ...emptySetUp(), account_name: "Cash box", account_type: "cash" }, "property", false), { account_name: "Cash box", account_type: "cash" }, "empty things are left out");
assert.equal(setUpPayload({ ...full, account_type: "other", institution_name: "Hubtel" }, "business", false).institution_name, "Hubtel");
assert.equal("institution_name" in setUpPayload({ ...full, institution_name: "Old" }, "business", false), false, "only for 'other'");

// Problems.
assert.equal(setUpProblem(full), null);
assert.equal(setUpProblem({ ...full, account_name: " " }), "Name the first account.");
assert.equal(setUpProblem({ ...full, account_type: "" }), "Choose the kind of account.");
assert.equal(setUpProblem({ ...full, account_type: "other" }), "Say where the account is kept.");
assert.match(setUpProblem({ ...full, currency: "G" }), /three letters/);
assert.equal(ACCOUNT_TYPES.length, 5);
assert.deepEqual(peopleToPick([{ id: "1", name: "Ama" }, { id: "2", name: null }]).map((p) => p.label), ["Ama", "A family member"]);
assert.deepEqual(peopleToPick(undefined), []);

// A book several places share.
assert.equal(usedByWords(0), "");
assert.equal(usedByWords(undefined), "", "an older server doesn't say");
assert.equal(usedByWords(1), "Also used by 1 place");
assert.equal(usedByWords(3), "Also used by 3 places");
assert.equal(bookChoiceLabel({ name: "Family", currency: "GHS", used_by_places: 2 }), "Family (GHS) \u00b7 Also used by 2 places");
assert.equal(bookChoiceLabel({ name: "Family", currency: "GHS" }), "Family (GHS)");
assert.equal(booksToUseQuery("business", "b 1"), "?kind=business&area_id=b%201");
assert.equal(booksToUseQuery(null, null), "");
assert.equal(SHARED_BOOK_LINE, "Only this place's money is shown.");

// Sharing a book.
assert.equal(mayShare({ can_manage: true }), true);
assert.equal(mayShare({}), false);
assert.equal(mayShare(null), false);
const members = [{ username: "ama", display_name: "Ama" }, { username: "kofi", display_name: "Kofi" }, { username: "me", display_name: "Me" }, { username: null, display_name: "Baby" }, { username: "old", display_name: "Old", is_deceased: true }];
assert.deepEqual(shareChoices(members, [{ id: "g", username: "ama", level: "view", name: "Ama" }], "me"), [{ id: "kofi", label: "Kofi" }], "not yourself, not someone who has it, not someone with no account");
assert.deepEqual(sharePayload("kofi", "manage"), { username: "kofi", level: "manage" });
assert.equal(levelWords("view"), "Can look");
assert.equal(levelWords("manage"), "Can manage");
assert.equal(levelWords("odd"), "odd");
console.log("placeBooks ok");
