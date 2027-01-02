import test from "node:test";
import assert from "node:assert/strict";
import {
  applySuggestion, chargeBody, chargeProblem, draftsToSteps, dropWorkedOut, encodeCharge, groupProviders, NO_CHARGE, parseCharge, ratesLines,
  stepsLine, stepsProblem, suggestQuery, syncCurrent, totalLeaving, typeCharge,
} from "../src/lib/charges.ts";

const answer = (over = {}) => ({ applies: true, charge: "0.75", movement: "other", movements: [{ key: "other", label: "Other wallet" }], provider: "Alpha Pay", known: true, checked: true, currency: "GHS", ...over });

const asked = { account: "a1", to: "", amount: "100" };
const on = (over = {}) => ({ ...NO_CHARGE, uid: "u", cur: asked, ...over });

test("nothing is sent without an account, or when removed or zero", () => {
  const ready = on({ amount: "0.75", movement: "other", forAccount: "a1", forAmount: "100" });
  assert.deepEqual(chargeBody(encodeCharge(ready), null), {});
  assert.deepEqual(chargeBody(encodeCharge(ready), "a1"), { charge: "0.75", charge_movement: "other" });
  assert.deepEqual(chargeBody(encodeCharge({ ...ready, amount: "" }), "a1"), {});
  assert.deepEqual(chargeBody(encodeCharge({ ...ready, amount: "0" }), "a1"), {});
  assert.deepEqual(chargeBody("not json", "a1"), {});
});

test("an old charge is never sent for a new amount, destination or account", () => {
  const ready = on({ amount: "0.75", forAccount: "a1", forAmount: "100" });
  assert.deepEqual(chargeBody(encodeCharge({ ...ready, cur: { ...asked, amount: "500" } }), "a1"), {}, "the amount changed");
  assert.deepEqual(chargeBody(encodeCharge({ ...ready, cur: { ...asked, to: "a9" } }), "a1"), {}, "the destination changed");
  assert.deepEqual(chargeBody(encodeCharge(ready), "a2"), {}, "another account");
  const typed = on({ amount: "2", edited: true, forAccount: "a1" });
  assert.deepEqual(chargeBody(encodeCharge({ ...typed, cur: { ...asked, amount: "500" } }), "a1"), { charge: "2" }, "a typed one stays for its account");
  assert.deepEqual(chargeBody(encodeCharge(typed), "a2"), {});
});

test("a charge for another account is dropped, typed or not", () => {
  const typed = on({ amount: "2", edited: true, forAccount: "a1" });
  const moved = syncCurrent(typed, { ...asked, account: "a2" }, "u");
  assert.equal(moved.amount, "");
  assert.equal(moved.edited, false);
  assert.equal(moved.cur.account, "a2");
  assert.equal(syncCurrent(typed, asked, "u"), typed, "nothing changed");
});

test("clearing a typed charge takes it off for this account, and a new account asks again", () => {
  const typed = on({ amount: "2", edited: true, forAccount: "a1" });
  const cleared = typeCharge(typed, "");
  assert.equal(cleared.edited, false);
  assert.equal(cleared.removedFor, "a1");
  assert.equal(applySuggestion(cleared, answer(), asked), null, "stays removed for the same account");
  const other = syncCurrent(cleared, { ...asked, account: "a2" }, "u");
  assert.notEqual(applySuggestion(other, answer(), { ...asked, account: "a2" }), null);
  assert.equal(typeCharge(cleared, "1.5").edited, true);
});

test("a late answer for another account is ignored", () => {
  assert.equal(applySuggestion(on(), answer(), { ...asked, account: "a0" }), null);
});

test("when no answer comes, what was worked out is dropped but a typed charge stays", () => {
  const auto = on({ amount: "0.75", forAccount: "a1", forAmount: "100" });
  assert.equal(dropWorkedOut(auto).amount, "");
  assert.equal(dropWorkedOut(on({ amount: "2", edited: true })), null);
});

test("a badly typed charge is named", () => {
  assert.equal(chargeProblem(encodeCharge({ ...NO_CHARGE, amount: "abc" })), "Write the charge like 0.75.");
  assert.equal(chargeProblem(encodeCharge({ ...NO_CHARGE, amount: "1.5" })), null);
  assert.equal(chargeProblem(""), null);
});

test("the total leaving adds the charge", () => {
  assert.equal(totalLeaving("100", "0.75"), "100.75");
  assert.equal(totalLeaving("100", null), null);
  assert.equal(totalLeaving("", "1"), null);
});

test("a suggestion fills an empty line but never overwrites a typed or removed one", () => {
  const filled = applySuggestion(on(), answer(), asked);
  assert.equal(filled.amount, "0.75");
  assert.equal(filled.forAccount, "a1");
  assert.equal(filled.forAmount, "100");
  const typed = on({ amount: "2", edited: true, forAccount: "a1" });
  assert.deepEqual(applySuggestion(typed, answer(), asked), { ...typed, movement: "other" });
  assert.equal(applySuggestion({ ...typed, movement: "bank" }, answer(), asked), null);
  assert.equal(applySuggestion(on({ removedFor: "a1" }), answer(), asked), null);
  assert.equal(applySuggestion(on({ amount: "0.75", movement: "other" }), answer({ applies: false }), asked).amount, "");
  assert.equal(applySuggestion(on(), answer({ applies: false }), asked), null);
});

test("the request for a suggestion needs an account", () => {
  assert.equal(suggestQuery({ account: "", amount: "5" }), null);
  assert.equal(suggestQuery({ account: "a1", amount: "5", to: "a2", movement: "bank" }), "account_id=a1&amount=5&to_account_id=a2&movement=bank");
  assert.equal(suggestQuery({ account: "a1", amount: "x" }), "account_id=a1&amount=0");
});

test("charges read at a glance", () => {
  const steps = [{ up_to: "100", flat: "0", percent: "0", min: null, max: null }, { up_to: "1000", flat: "0", percent: "0.75", min: null, max: null }, { up_to: null, flat: "7.50", percent: "0", min: null, max: null }];
  assert.equal(stepsLine(steps), "Free to 100, then 0.75% to 1,000, then 7.5");
  assert.equal(stepsLine([]), "Not set");
  assert.deepEqual(ratesLines({ other: steps }, [{ key: "other", label: "Other wallet" }, { key: "atm", label: "ATM" }]).map((r) => r.label), ["Other wallet"]);
});

test("typed steps are checked and turned into what the server takes", () => {
  assert.equal(stepsProblem([{ up_to: "", flat: "", percent: "", min: "", max: "" }]), null);
  assert.match(stepsProblem([{ up_to: "", flat: "1", percent: "", min: "", max: "" }, { up_to: "", flat: "2", percent: "", min: "", max: "" }]), /last step/);
  assert.match(stepsProblem([{ up_to: "100", flat: "0", percent: "", min: "", max: "" }, { up_to: "50", flat: "1", percent: "", min: "", max: "" }, { up_to: "", flat: "2", percent: "", min: "", max: "" }]), /higher/);
  assert.match(stepsProblem([{ up_to: "100", flat: "x", percent: "", min: "", max: "" }]), /number/);
  const out = draftsToSteps([{ up_to: "100", flat: "", percent: "", min: "", max: "" }, { up_to: "", flat: "", percent: "1", min: "0.5", max: "20" }]);
  assert.deepEqual(out, [{ up_to: "100", flat: "0", percent: "0", min: null, max: null }, { up_to: null, flat: "0", percent: "1", min: "0.5", max: "20" }]);
});

test("providers group into mobile money and banks", () => {
  const g = groupProviders([{ id: "1", name: "First Bank", kind: "bank" }, { id: "2", name: "Alpha Pay", kind: "mobile" }, { id: "3", name: "Second Bank", kind: "bank" }]);
  assert.deepEqual(g.map((x) => [x.title, x.rows.map((r) => r.name)]), [["Mobile money", ["Alpha Pay"]], ["Banks", ["First Bank", "Second Bank"]]]);
  assert.deepEqual(parseCharge(undefined), NO_CHARGE);
});

test("typed charges become rates, and a mistake names its movement", async () => {
  const { draftsFromRates, ratesFromDrafts, ratesProblem } = await import("../src/lib/charges.ts");
  const moves = [{ key: "other", label: "Other wallet" }, { key: "atm", label: "ATM" }];
  const d = draftsFromRates({ other: [{ up_to: null, flat: "0", percent: "1", min: "0.5", max: null }] }, moves);
  assert.equal(d.atm.length, 1, "an empty step to type into");
  assert.deepEqual(ratesFromDrafts(d), { other: [{ up_to: null, flat: "0", percent: "1", min: "0.5", max: null }] });
  assert.equal(ratesProblem(d, moves), null);
  d.atm = [{ up_to: "", flat: "x", percent: "", min: "", max: "" }];
  assert.match(ratesProblem(d, moves), /^ATM: /);
});
