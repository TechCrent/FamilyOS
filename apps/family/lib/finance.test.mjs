import assert from "node:assert/strict";
import { fundShares, hideAmount, isAmount, maskFigures, money, paymentActions, paymentNeedsYou, perCurrency, signedMoney, totals, txTone } from "./finance.ts";

assert.equal(hideAmount("−GHS 1,250.00"), "GHS *****", "no sign, no size");
assert.equal(hideAmount("+GHS 4.00"), "GHS *****");
assert.equal(hideAmount("GHS 10.00 · USD 5.00"), "GHS ***** · USD *****");
assert.equal(hideAmount("12"), "*****");
assert.equal(maskFigures("LN-1: repaid GHS 1,500.00 (interest 449.75) at 24.00%", hideAmount), "LN-1: repaid GHS ***** (interest *****) at 24.00%", "amounts inside a sentence");
assert.equal(maskFigures("GHS 80.50, Taxi", (v) => v), "GHS 80.50, Taxi", "shown as it is");

assert.equal(money("1250", "GHS"), "GHS 1,250.00");
assert.equal(money(null, "GHS"), "–");
assert.deepEqual(totals([{ amount: "10.50", currency: "GHS" }, { amount: "4.50", currency: "GHS" }, { amount: "2", currency: "USD" }]), ["GHS 15.00", "USD 2.00"]);
assert.equal(totals([]), null);
assert.equal(totals([{ amount: "0.00", currency: "GHS" }]), null, "nothing owed reads as nothing");

const none = { send: false, paid: false, failed: false, cancel: false };
assert.deepEqual(paymentActions({ status: "pending_approval", prepared_by_me: false }, { approve: true }), { approve: true, reject: true, ...none });
assert.deepEqual(paymentActions({ status: "pending_approval", prepared_by_me: true }, { approve: true }), { approve: false, reject: false, ...none }, "nobody approves what they prepared");
assert.deepEqual(paymentActions({ status: "approved", prepared_by_me: false }, { approve: true }), { approve: false, reject: false, ...none });
// The server's own list wins: a keeper sees Sent and Paid, whoever may not sees nothing.
assert.deepEqual(paymentActions({ status: "approved", prepared_by_me: false, actions: ["initiate", "settle"] }, { approve: false }), { approve: false, reject: false, send: true, paid: true, failed: false, cancel: false });
assert.deepEqual(paymentActions({ status: "approved", prepared_by_me: false, actions: [] }, { approve: true }), { approve: false, reject: false, ...none });
assert.equal(paymentNeedsYou({ status: "approved", prepared_by_me: false, actions: ["initiate", "settle"] }, { approve: false }), true);
assert.equal(paymentNeedsYou({ status: "initiated", prepared_by_me: false, actions: ["settle", "fail"] }, { approve: false }), true);
assert.equal(paymentNeedsYou({ status: "approved", prepared_by_me: false, actions: ["cancel"] }, { approve: true }), false);

assert.ok(isAmount("12"));
assert.ok(isAmount("12.5"));
assert.ok(!isAmount("12.555"));
assert.ok(!isAmount("0"));
assert.ok(!isAmount("-3"));

assert.equal(signedMoney({ direction: "in", amount: "40", currency: "GHS" }), "+GHS 40.00");
assert.equal(signedMoney({ direction: "out", amount: "12", currency: "GHS" }), "−GHS 12.00");
assert.equal(signedMoney({ direction: "move", amount: "5", currency: "GHS" }), "GHS 5.00");
assert.equal(signedMoney({ direction: "in", amount: null, currency: "GHS" }), "", "under-18s see no amount");
assert.equal(txTone({ direction: "in", status: "expected" }), "expected");
assert.equal(txTone({ direction: "out", status: "settled" }), "out");

const book = (group, held, currency = "GHS") => ({ group, currencies: [{ currency, held }] });
assert.deepEqual(fundShares([book("businesses", "75.00"), book("properties", "25.00")]), [{ group: "businesses", share: 0.75 }, { group: "properties", share: 0.25 }]);
assert.deepEqual(fundShares([book("businesses", "75.00"), book("properties", "25.00", "USD")]), [], "currencies are never compared");
assert.deepEqual(fundShares([book("businesses", "75.00"), book("properties", "-5.00")]), [], "below zero can't be a share");
assert.deepEqual(fundShares([]), []);
assert.equal(perCurrency([{ currency: "GHS", amount: "10" }, { currency: "USD", amount: "0" }]), "GHS 10.00");
assert.equal(perCurrency([]), "None");
console.log("finance ok");
