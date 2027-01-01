import assert from "node:assert/strict";
import {
  allowedReview, goesAheadLine, offersConditional, changeView, daysToRestore, deleteView, foldPages, frozenWords, openPage, offeredDecisions, ownerLine, placeCan, placeMeta, privacyLabel,
  ownerAlone, placeActionIds, registerPayload, requestActions, reviewWord, openAsks, successorAskLine,
} from "./place.ts";

// Buttons come only from the server's list; an older server sends none, so nothing new shows.
assert.equal(placeCan({ can: ["edit", "delete"] }, "delete"), true);
assert.equal(placeCan({ can: ["edit"] }, "delete"), false);
assert.equal(placeCan({}, "edit"), false, "an older server sends no list");
assert.equal(placeCan(null, "edit"), false);

assert.equal(privacyLabel({ ownership_choice: "private" }), "Private");
assert.equal(privacyLabel({ ownership_choice: "family" }), "Family");
assert.equal(privacyLabel({ ownership_choice: "" }), null, "not chosen yet shows nothing");
assert.equal(privacyLabel({}), null);
assert.equal(privacyLabel({ ownership_choice: "business" }), null);
assert.equal(ownerLine({ mine: true, owner_name: "Ama" }), "Yours");
assert.equal(ownerLine({ owner_name: "Ama" }), "Owner: Ama");
assert.equal(ownerLine({}), null);
assert.equal(placeMeta({ ownership_choice: "private", mine: true }, ["Land"]), "Private · Yours · Land");
assert.equal(placeMeta({}, ["Land", null]), "Land");

assert.equal(frozenWords(null), null);
assert.match(frozenWords({ cause_label: "The owner has died", caretaker_name: "Kofi" }), /Kofi keeps it going/);
assert.match(frozenWords({ cause_label: "The owner has died" }), /on hold/);

assert.equal(reviewWord("return"), "needs_information");
assert.equal(reviewWord("send_back"), "needs_information");
assert.equal(reviewWord("approve"), "approve");
assert.equal(reviewWord("watch"), null);

assert.equal(requestActions(null), null);
const waiting = { id: "1", kind: "register", status: "waiting", status_label: "Waiting", approval_id: "a1", can_withdraw: false, decisions: ["approve", "reject"] };
assert.equal(requestActions({ ...waiting, kind: "delete" }).answerId, "a1");
assert.equal(requestActions({ ...waiting, kind: "register" }).answerId, null, "a registration has the page's own buttons");
assert.equal(requestActions({ ...waiting, decisions: [] }).answerId, null, "no answer to give, no link");
assert.equal(requestActions({ ...waiting, decisions: ["approve"], approval_id: null }).answerId, null);
assert.equal(requestActions({ ...waiting, can_withdraw: true }).withdraw, true);

// Old review buttons are cut to what the request allows; with no list the old rule stays.
assert.deepEqual(allowedReview(["approve", "needs_information", "reject"], waiting), ["approve", "reject"]);
assert.deepEqual(allowedReview(["approve", "needs_information", "reject"], { ...waiting, decisions: ["return"] }), ["needs_information"]);
assert.deepEqual(allowedReview(["approve", "reject"], null), ["approve", "reject"]);
assert.deepEqual(allowedReview(["approve", "reject"], { ...waiting, decisions: undefined }), ["approve", "reject"]);

// A phone that makes no choice sends none.
assert.deepEqual(registerPayload(null, { name: "A" }), { name: "A" });
assert.deepEqual(registerPayload("private", { name: "A" }), { name: "A", ownership_choice: "private" });
assert.deepEqual(registerPayload("family", { name: "A" }, "p9"), { name: "A", ownership_choice: "family", owner_person_id: "p9" });

// Delete: blockers stop it; two adults means a choice; one is sent along; alone needs none.
assert.equal(deleteView(null).ready, false);
const ok = { allowed: true, blockers: [], adults: [{ id: "a", name: "Ama" }, { id: "b", name: "Kofi" }], words: "The console and one adult must agree." };
assert.equal(deleteView(ok).pickAdult, true);
assert.equal(deleteView({ ...ok, adults: [ok.adults[0]] }).soleAdult, "a");
assert.equal(deleteView({ ...ok, adults: [ok.adults[0]] }).pickAdult, false);
assert.equal(deleteView({ ...ok, alone: "after_7_days", adults: [] }).pickAdult, false);
const blocked = deleteView({ allowed: false, why_not: "Not now.", blockers: ["Rent is unpaid."], adults: ok.adults });
assert.equal(blocked.blocked, true);
assert.deepEqual(blocked.problems, ["Rent is unpaid."], "the blockers, not the sentence that repeats them");
assert.deepEqual(deleteView({ allowed: false, why_not: "There is already a request." }).problems, ["There is already a request."]);
assert.equal(blocked.pickAdult, false, "nothing to pick while it is blocked");
assert.equal(deleteView({ allowed: true, blockers: ["Open repairs."] }).blocked, true);
assert.equal(changeView(ok).pickAdult, false);

assert.equal(daysToRestore("2026-12-30T00:00:00Z", new Date("2026-12-28T12:00:00Z")), 2);
assert.equal(daysToRestore("2026-12-01T00:00:00Z", new Date("2026-12-28T12:00:00Z")), 0);

// Four pages at most; the rest sit under More.
const p = (id) => ({ id });
assert.deepEqual(foldPages([p("a"), p("b"), p("c"), p("d")], p("more")).bar.map((x) => x.id), ["a", "b", "c", "d"]);
const folded = foldPages([p("a"), p("b"), p("c"), p("d"), p("e"), p("f")], p("more"));
assert.deepEqual(folded.bar.map((x) => x.id), ["a", "b", "c", "more"]);
assert.deepEqual(folded.rest.map((x) => x.id), ["d", "e", "f"]);
assert.deepEqual(openPage("e", null, folded.bar, folded.rest), { tab: "more", page: "e" }, "a button or link straight to it");
assert.deepEqual(openPage("more", "d", folded.bar, folded.rest), { tab: "more", page: "d" }, "opened from the More list");
assert.deepEqual(openPage("more", null, folded.bar, folded.rest), { tab: "more", page: "more" });
assert.deepEqual(openPage("b", "d", folded.bar, folded.rest), { tab: "b", page: "b" });
assert.deepEqual(openPage("gone", null, folded.bar, folded.rest), { tab: "a", page: "a" });
assert.deepEqual(foldPages([], p("more")).bar, []);
assert.deepEqual(foldPages([p("a")], p("more"), 4, true).bar.map((x) => x.id), ["a", "more"], "actions to offer add More");
assert.deepEqual(foldPages([p("a"), p("b"), p("c"), p("d")], p("more"), 4, true).bar.map((x) => x.id), ["a", "b", "c", "more"]);
assert.deepEqual(foldPages([p("a"), p("b"), p("c"), p("d")], p("more"), 4, true).rest.map((x) => x.id), ["d"]);

// The actions offered follow the server's list, in a fixed order.
assert.deepEqual(placeActionIds({ can: ["delete", "edit", "successor", "make_family"] }, { edit: true }), ["edit", "make_family", "successor", "delete"]);
assert.deepEqual(placeActionIds({ can: ["choose_private", "choose_family"] }, {}), ["make_family", "make_private"], "not chosen yet: both ways in");
assert.deepEqual(placeActionIds({ can: ["edit", "moved_out"] }, {}), [], "no screen for it, no button");
assert.deepEqual(placeActionIds({}, { edit: true, movedOut: true }), [], "an older server offers nothing new");
assert.deepEqual(placeActionIds({ can: ["moved_out"] }, { movedOut: true }), ["moved_out"]);

// An approval offers what the server lists; an older server lists nothing, so all three stay.
const all = ["approve", "return", "reject"];
assert.deepEqual(offeredDecisions(all, {}), all);
assert.deepEqual(offeredDecisions(all, { decisions: ["approve", "reject"] }), ["approve", "reject"]);
assert.deepEqual(offeredDecisions(all, { decisions: ["send_back"] }), ["return"]);
assert.deepEqual(offeredDecisions(all, { decisions: [] }), []);

assert.equal(successorAskLine({ owner: "Ama", what: "a private property" }), "Ama named you to take over a private property.");
assert.equal(successorAskLine({ owner: "", what: "" }), "Someone named you to take over their things.");
assert.deepEqual(openAsks([{ answer: "asked" }, { answer: "yes" }, { answer: "no" }]), [{ answer: "asked" }]);

// Your own private book: no approver named means nobody is asked; an older server still names some.
assert.equal(ownerAlone({ private_book: true, approvers: [], console_approves: false }), true);
assert.equal(ownerAlone({ private_book: true, approvers: [{ id: "a" }] }), false);
assert.equal(ownerAlone({ private_book: true, approvers: [], console_approves: true }), false);
assert.equal(ownerAlone({ private_book: false, approvers: [] }), false, "a family book always has someone to ask");
assert.equal(ownerAlone({ private_book: true, approvers: [{ id: "a" }], owner_alone: true }), true, "the server's own word wins");
assert.equal(ownerAlone({ private_book: true, approvers: [], owner_alone: false }), false);

assert.equal(offersConditional({}), true);
assert.equal(offersConditional({ decisions: ["approve", "reject"] }), false);
assert.equal(offersConditional({ decisions: ["approve", "conditional"] }), true);
assert.equal(goesAheadLine({ goes_ahead_at: "2027-01-05" }, (d) => d), "Goes ahead on 2027-01-05 unless you call it off.");
assert.equal(goesAheadLine({ goes_ahead_at: null }, (d) => d), null);
assert.equal(goesAheadLine(null, (d) => d), null);

console.log("place ok");
