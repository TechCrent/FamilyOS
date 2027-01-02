import assert from "node:assert/strict";
import {
  chargeNote, editedChargeAmount, FRESH_EDIT, chargeAmount, chargeBody, chargeMovement, chargeProblem, draftToRates, emptyStep, isChargeAmount, mayAsk, movementChoices, plusCharge,
  providerFields, providerKind, providerOptions, ratesProblem, ratesToDraft, stepWords, suggestPath, NEW_PROVIDER,
} from "./charges.ts";

const sug = { applies: true, charge: "0.75", movement: "other", movements: [{ key: "same", label: "Same network" }, { key: "other", label: "Another network" }], provider: "Alpha Pay", known: true, checked: true, currency: "GHS" };

// Asked only once the account and a real amount are there.
assert.equal(mayAsk("", "10"), false);
assert.equal(mayAsk("a1", ""), false);
assert.equal(mayAsk("a1", "0"), false);
assert.equal(mayAsk("a1", "10.5"), true);
assert.equal(suggestPath({ accountId: "a1", amount: " 120.50 " }), "/finance/charges/suggest/?account_id=a1&amount=120.50");
assert.equal(suggestPath({ accountId: "a1", amount: "5", toAccountId: "b2", movement: "bank" }), "/finance/charges/suggest/?account_id=a1&amount=5&to_account_id=b2&movement=bank");

// The server's number shows until the person types or removes it.
assert.equal(chargeAmount(FRESH_EDIT, sug), "0.75");
assert.equal(chargeAmount({ mode: "typed", typed: "1.20", movement: "" }, sug), "1.20");
assert.equal(chargeAmount({ mode: "typed", typed: "abc", movement: "" }, sug), "");
assert.equal(chargeAmount({ mode: "removed", typed: "", movement: "" }, sug), "");
assert.equal(chargeAmount(FRESH_EDIT, { ...sug, applies: false }), "", "nothing where it doesn't apply");
assert.equal(chargeAmount(FRESH_EDIT, { ...sug, charge: null }), "");
assert.equal(chargeAmount(FRESH_EDIT, null), "", "a failed suggestion never blocks");
assert.equal(chargeAmount({ mode: "typed", typed: "2", movement: "" }, null), "", "no suggestion at all: nothing is sent");

// Movement: the person's choice first.
assert.equal(chargeMovement(FRESH_EDIT, sug), "other");
assert.equal(chargeMovement({ ...FRESH_EDIT, movement: "same" }, sug), "same");
assert.equal(chargeMovement(FRESH_EDIT, null), "");
assert.equal(movementChoices(sug).length, 2);
assert.equal(movementChoices(sug, "b2").length, 0, "a chosen to-account settles it");
assert.equal(movementChoices({ ...sug, applies: false }).length, 0);
assert.equal(movementChoices({ ...sug, movements: [{ key: "x", label: "X" }] }).length, 0);

// What is sent: both keys or neither.
assert.deepEqual(chargeBody("0.75", "other"), { charge: "0.75", charge_movement: "other" });
assert.deepEqual(chargeBody("0.75", ""), { charge: "0.75" });
assert.deepEqual(chargeBody("", "other"), {});
assert.deepEqual(chargeBody("0", "other"), {});
assert.deepEqual(chargeBody("0.00", "other"), {});

assert.equal(plusCharge("100", "0.75"), "100.75");
assert.equal(plusCharge("0.10", "0.20"), "0.30");
assert.equal(plusCharge("50", ""), "50");
assert.equal(isChargeAmount("0.75"), true);
assert.equal(isChargeAmount("-1"), false);
assert.equal(isChargeAmount("1.234"), false);
assert.equal(chargeProblem(""), null);
assert.equal(chargeProblem("0.75"), null);
assert.match(chargeProblem("x") || "", /charge/);

// Steps.
const rates = { same: [{ up_to: "100", flat: "0", percent: "0", min: null, max: null }, { up_to: "1000", flat: "0", percent: "0.75", min: null, max: null }, { up_to: null, flat: "7.5", percent: "0", min: null, max: null }] };
const draft = ratesToDraft(rates);
assert.equal(draft.same.length, 3);
assert.equal(draft.same[2].up_to, "");
assert.equal(ratesProblem(draft), null);
assert.deepEqual(draftToRates(draft).same[2], { up_to: null, flat: "7.5", percent: "0", min: null, max: null });
assert.equal(draftToRates({ same: [emptyStep()] }).same, undefined, "an empty step is dropped");
assert.match(ratesProblem({ x: [{ ...emptyStep(), up_to: "100" }, { ...emptyStep(), up_to: "50" }, emptyStep()] }) || "", /higher/);
assert.match(ratesProblem({ x: [{ ...emptyStep(), flat: "a" }] }) || "", /number/);
assert.match(ratesProblem({ x: [{ ...emptyStep(), percent: "101" }] }) || "", /100/);
assert.match(ratesProblem({ x: [{ ...emptyStep(), min: "5", max: "2" }] }) || "", /lowest/);
assert.match(ratesProblem({ x: [emptyStep(), emptyStep()] }) || "", /up to/i);
assert.equal(stepWords(rates.same[0], null), "Up to 100: free");
assert.equal(stepWords(rates.same[1], "100"), "Up to 1,000: 0.75%");
assert.equal(stepWords(rates.same[2], "1000"), "Above: 7.50");

// Banks and networks.
const list = [{ id: "m", name: "Alpha Pay", kind: "mobile", rates: {} }, { id: "g", name: "First Bank", kind: "bank", rates: {} }];
assert.deepEqual(providerOptions(list, "mobile"), [{ id: "m", label: "Alpha Pay" }, { id: NEW_PROVIDER, label: "Another one" }]);
assert.equal(providerKind("bank"), "bank");
assert.equal(providerKind("mobile_money"), "mobile");
assert.equal(providerKind("cash"), null);
assert.deepEqual(providerFields("m"), { provider_id: "m" });
assert.deepEqual(providerFields(NEW_PROVIDER), {});
assert.deepEqual(providerFields(NEW_PROVIDER, " Absa "), { provider_id: { new: "Absa" } });
assert.deepEqual(providerFields(""), {});
assert.equal(chargeNote("0.75", "GHS"), "+ GHS 0.75 charge");
assert.equal(chargeNote("1250", "GHS"), "+ GHS 1,250.00 charge");
assert.equal(chargeNote("0", "GHS"), "");
assert.equal(chargeNote(null, "GHS"), "");
assert.equal(chargeNote("2"), "+ 2.00 charge");
// Editing a record's charge: a blank or half-typed box never removes it.
const typedEdit = (typed) => ({ mode: "typed", typed, movement: "" });
assert.deepEqual(editedChargeAmount({ shown: true, edit: typedEdit(""), worked: "", hasCharge: true }).amount, null);
assert.ok(editedChargeAmount({ shown: true, edit: typedEdit(""), worked: "", hasCharge: true }).problem);
assert.ok(editedChargeAmount({ shown: true, edit: typedEdit("5."), worked: "", hasCharge: true }).problem);
assert.deepEqual(editedChargeAmount({ shown: true, edit: typedEdit(" 1.50 "), worked: "", hasCharge: true }), { amount: "1.50", problem: null });
assert.deepEqual(editedChargeAmount({ shown: true, edit: { mode: "removed", typed: "", movement: "" }, worked: "", hasCharge: true }), { amount: "", problem: null });
assert.deepEqual(editedChargeAmount({ shown: true, edit: { mode: "removed", typed: "", movement: "" }, worked: "", hasCharge: false }), { amount: null, problem: null });
assert.deepEqual(editedChargeAmount({ shown: true, edit: FRESH_EDIT, worked: "0.75", hasCharge: false }), { amount: "0.75", problem: null });
assert.ok(editedChargeAmount({ shown: true, edit: FRESH_EDIT, worked: "", hasCharge: false }).problem);
assert.ok(editedChargeAmount({ shown: false, edit: FRESH_EDIT, worked: "", hasCharge: true }).problem, "typed by hand where nothing is worked out");
console.log("charges ok");
