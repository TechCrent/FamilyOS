import assert from "node:assert/strict";
import { amountProblem, amountText, cancelLabel, createPayload, dealCan, dealMeta, dealPages, dealTotalRows, mainAction, moneyChoices, moreActions, moveLine, moveTone, signTone, toned, partnerStatus, percentProblem, proofChoices } from "./deals.ts";

assert.equal(dealCan({ can: ["edit"] }, "edit"), true);
assert.equal(dealCan({ can: ["edit"] }, "delete"), false);
assert.equal(dealCan({}, "edit"), false, "an older server lists nothing, so nothing is offered");

assert.equal(amountText(null, "GHS"), "Hidden", "never 0 for a hidden amount");
assert.equal(amountText("12000.00", "GHS"), "GHS 12,000.00");

assert.equal(moveTone({ kind: "money_back", status: "recorded", undone: false }), "in");
for (const kind of ["cost", "share_paid"]) assert.equal(moveTone({ kind, status: "waiting", undone: false }), "out");
assert.equal(moveTone({ kind: "put_in", status: "recorded", undone: false, partner_ours: true }), "out");
assert.equal(moveTone({ kind: "put_in", status: "recorded", undone: false, partner_ours: false }), "move", "a partner's money never touched our account");
assert.equal(moveTone({ kind: "money_back", status: "recorded", undone: true }), "move", "undone money has no colour");
assert.equal(moveTone({ kind: "cost", status: "declined", undone: false }), "move");
assert.equal(moveTone({ kind: "settle", status: "recorded", undone: false }, "-20"), "out", "closing at a loss is red");
assert.deepEqual(["5", "-5", "0", null].map(signTone), ["in", "out", "move", "move"]);
assert.equal(toned("3000", "GHS", "in"), "+GHS 3,000.00");
assert.equal(toned("-500", "GHS", "out"), "\u2212GHS 500.00", "one minus, never two");
assert.equal(toned(null, "GHS", "in"), "Hidden");

assert.equal(mainAction({ status: "open", can: ["add_money", "edit"] }), "add_money");
assert.equal(mainAction({ status: "open", can: ["agree", "leave", "add_money"] }), "agree");
assert.equal(mainAction({ status: "closing", can: ["confirm", "dispute"] }), "confirm");
assert.equal(mainAction({ status: "closing", can: ["pay_share", "cancel"] }), "pay_share");
assert.equal(mainAction({ status: "open", can: ["choose_book", "edit"] }), "choose_book");
assert.equal(mainAction({ status: "closed", can: [] }), null);

assert.deepEqual(dealPages({ partners: [], moves: [], can: [] }), ["overview"]);
assert.deepEqual(dealPages({ partners: [{}], moves: [{}], can: [] }), ["overview", "money", "partners", "documents"]);
assert.deepEqual(dealPages({ partners: [], moves: [], can: ["add_money"] }), ["overview", "money"]);

assert.deepEqual(moreActions({ status: "open", can: ["edit", "delete", "copy", "approve_payment"] }), ["edit", "copy"], "only the deal's own actions, only from can");
assert.deepEqual(moreActions({ status: "open", can: [] }), []);
assert.equal(cancelLabel({ status: "closing" }), "Call the closing off");
assert.equal(cancelLabel({ status: "open" }), "Call the deal off");

assert.deepEqual(moneyChoices({ status: "open", can: [] }), []);
assert.deepEqual(moneyChoices({ status: "open", can: ["add_money"] }).map((c) => c.id), ["put_in", "cost", "money_back"]);
assert.deepEqual(moneyChoices({ status: "closing", can: ["pay_share"] }).map((c) => c.id), ["share_paid"]);

assert.ok(amountProblem(""));
assert.ok(amountProblem("0"));
assert.ok(amountProblem("12.345"));
assert.equal(amountProblem("1500.50"), null);
assert.equal(percentProblem([]), null);
assert.equal(percentProblem(["40", ""]), null);
assert.match(percentProblem(["60", "50"]), /more than 100/);
assert.match(percentProblem(["120"]), /0 to 100/);

const body = createPayload({
  ownership: "family", name: " Land sale ", what: "", currency: "ghs", holder: "us", profit_split: "equal", loss_split: "money", starts_on: "", ends_on: "2027-03-01",
  expected_return: "", our_percent: "", notes: "", entity_id: "", account_id: "", owner_person_id: "", run_by_person_id: "p1",
  partners: [{ key: "a", person_id: "x1", name: "", percent: "" }, { key: "b", person_id: "", name: " Kofi ", percent: "30" }],
});
assert.deepEqual(body, { ownership: "family", name: "Land sale", currency: "GHS", holder: "us", profit_split: "equal", loss_split: "money", ends_on: "2027-03-01", run_by_person_id: "p1",
  partners: [{ person_id: "x1" }, { name: "Kofi", percent: "30" }] });

assert.equal(dealMeta({ ownership: "private", mine: true, owner_name: "A", run_by_name: null, holder_label: "", ends_on: null, put_in_total: "10", currency: "GHS", amounts_hidden: false }, (d) => d), "Private · Yours · GHS 10.00 put in");
assert.equal(dealMeta({ ownership: "family", mine: false, owner_name: "", run_by_name: "Ama", holder_label: "", ends_on: "d", amounts_hidden: true, currency: "GHS" }, (d) => d), "Family · Run by Ama · ends d");
assert.equal(moveLine({ kind_label: "Money put in", amount: null, currency: "GHS", partner_name: "Ama", status: "waiting", status_label: "Waiting", undone: false }), "Money put in · Ama · Hidden · Waiting");

assert.deepEqual(partnerStatus({ ours: false, family: true, agreed: false, confirmed: false, dispute_note: "" }, false), { label: "Asked", tone: "warning" });
assert.deepEqual(partnerStatus({ ours: false, family: true, agreed: true, confirmed: true, dispute_note: "" }, true), { label: "Confirmed", tone: "success" });
assert.equal(partnerStatus({ ours: true, family: false, agreed: true, confirmed: false, dispute_note: "No" }, true).label, "Disputed");
assert.equal(partnerStatus({ ours: false, family: false, agreed: true, confirmed: false, dispute_note: "" }, false), null);

assert.deepEqual(proofChoices({ documents: [{ document: { id: "d1", title: "Agreement" } }] }), [{ id: "d1", label: "Agreement" }]);
assert.deepEqual(proofChoices(null), []);

assert.deepEqual(dealTotalRows(undefined), [], "an older server sends nothing");
assert.deepEqual(dealTotalRows({ in_deals: [], held_for_partners: [{ currency: "GHS", amount: "0.00" }] }), [], "empty is not shown");
assert.deepEqual(dealTotalRows({ in_deals: [{ currency: "GHS", amount: "12000.00" }] }).map((r) => r.label), ["In deals"]);
console.log("deals ok");
