import test from "node:test";
import assert from "node:assert/strict";
import { amountProblem, amountText, createBody, dealCan, dealFacts, moneyChoices, moveLine, moveTone, signTone, toned, toneClass, hideAmount } from "../src/lib/deals.ts";
import { TARGET_TYPE } from "../src/lib/place.ts";

test("a button comes only from the server's list", () => {
  assert.equal(dealCan({ can: ["add_money"] }, "add_money"), true);
  assert.equal(dealCan({ can: ["add_money"] }, "approve_payment"), false);
  assert.equal(dealCan({}, "add_money"), false);
  assert.deepEqual(moneyChoices({ can: [] }), []);
  assert.deepEqual(moneyChoices({ can: ["add_money", "pay_share"] }).map((c) => c.value), ["put_in", "cost", "money_back"], "the console never pays a share");
});

test("a hidden amount reads Hidden, never zero", () => {
  assert.equal(amountText(null, "GHS"), "Hidden");
  assert.equal(amountText("1500", "GHS"), "GHS 1,500.00");
  assert.match(moveLine({ kind_label: "Money back", amount: null, currency: "GHS", partner_name: null, status: "recorded", status_label: "Recorded", undone: false }), /Hidden/);
});

test("amounts and the new deal", () => {
  assert.ok(amountProblem(""));
  assert.ok(amountProblem("-5"));
  assert.equal(amountProblem("1500.50"), null);
  const body = createBody({ name: " Land ", what: "", currency: "ghs", holder: "", ends_on: "", profit_split: "", loss_split: "", run_by_person_id: "p1" });
  assert.deepEqual(body, { ownership: "family", name: "Land", currency: "GHS", holder: "us", profit_split: "money", loss_split: "money", run_by_person_id: "p1", partners: [] });
  assert.equal(TARGET_TYPE.deal, "deal");
  assert.deepEqual(dealFacts({ ownership: "family", run_by_name: null, amounts_hidden: true, currency: "GHS", holder_label: "" }), ["Family", "No one runs it yet"]);
});

test("money has the colours and signs of the Finance page", () => {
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
  assert.equal(toneClass("in"), "money-in");
  assert.equal(toneClass("move"), "");
  assert.equal(hideAmount("+GHS 3,000.00"), "GHS *****", "neither the size nor the sign shows");
});

test("only money going out can pay a charge", async () => {
  const { movesMoneyOut } = await import("../src/lib/deals.ts");
  assert.equal(movesMoneyOut("put_in"), true);
  assert.equal(movesMoneyOut("cost"), true);
  assert.equal(movesMoneyOut("money_back"), false);
});

test("a deal offers only open places in its own currency", async () => {
  const { dealAccounts } = await import("../src/lib/deals.ts");
  const accounts = [
    { id: "a", name: "Bank", currency: "GHS", status: "active", account_type: "bank" },
    { id: "b", name: "Dollars", currency: "USD", status: "active", account_type: "bank" },
    { id: "c", name: "Old", currency: "GHS", status: "closed", account_type: "bank" },
    { id: "m", name: "Pot", currency: "GHS", status: "active", account_type: "multi", places: [{ id: "p", name: "Cash", currency: "GHS", status: "active", account_type: "cash" }] },
  ];
  assert.deepEqual(dealAccounts(accounts, "GHS").map((x) => [x.id, x.name]), [["a", "Bank"], ["p", "Pot, Cash"]]);
  assert.deepEqual(dealAccounts(undefined, "GHS"), []);
});
