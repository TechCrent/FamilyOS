import assert from "node:assert/strict";
import { test } from "node:test";
import { accountOption, inPlaces, placeBody, placesOf, placesProblem, waitsFor } from "../src/lib/fundAccounts.ts";

const acc = (id, over = {}) => ({ id, name: id, account_type: "bank", currency: "GHS", status: "active", balance: "0", masked_reference: "", institution_name: "", ...over });
const ama = { id: "u1", name: "Ama" };
const multi = acc("m", { name: "Ama's account", account_type: "multi", keeper: ama,
  places: [acc("c", { name: "Cash", parent_id: "m", keeper: ama }), acc("x", { name: "Old", parent_id: "m", status: "closed" })] });

test("a multi-account is offered as its open places, never itself", () => {
  assert.deepEqual(placesOf([multi, acc("b"), acc("z", { status: "closed" })]).map((a) => [a.id, a.name]), [["c", "Ama's account, Cash"], ["b", "b"]]);
});

test("a default that is a multi-account becomes one of its places", () => {
  assert.equal(inPlaces({ accounts: [acc("b"), multi], default_account_id: "m" }).default_account_id, "c");
  assert.equal(inPlaces({ accounts: [acc("b")], default_account_id: "gone" }).default_account_id, null);
});

test("it says whose yes is needed, and nobody's when the money counts at once", () => {
  assert.equal(waitsFor(acc("a", { keeper: ama, may_move: false })), "Ama");
  assert.equal(waitsFor(acc("a", { keeper: ama, may_move: true })), null);
  assert.equal(waitsFor(acc("a", { may_move: true })), null);
  assert.equal(accountOption(acc("a", { keeper: ama })).label, "a (GHS, kept by Ama)");
});

test("places are checked before they are sent", () => {
  const p = (type, name = "", opening = "") => ({ type, name, opening });
  assert.match(placesProblem([]), /at least one/);
  assert.match(placesProblem([p("other")]), /Name each/);
  assert.match(placesProblem([p("cash"), p("bank", "cash")]), /different name/);
  assert.match(placesProblem([p("cash", "", "ten")]), /amount/);
  assert.equal(placesProblem([p("cash", "", "10"), p("other", "Fintech")]), null);
  assert.deepEqual(placeBody(p("other", "Fintech", "5")), { account_type: "other", name: "Fintech", institution_name: "Fintech", opening_balance: "5" });
});

test("a place carries its bank or network only when one is chosen", async () => {
  const { placeBody } = await import("../src/lib/fundAccounts.ts");
  assert.equal("provider_id" in placeBody({ type: "bank", name: "", opening: "" }), false);
  assert.equal(placeBody({ type: "bank", name: "", opening: "", provider_id: "x1" }).provider_id, "x1");
});
