import assert from "node:assert/strict";
import { test } from "node:test";
import { accountOption, inUse, waitsFor } from "../src/lib/fundAccounts.ts";

const acc = (id, over = {}) => ({ id, name: id, account_type: "bank", currency: "GHS", status: "active", balance: "0", masked_reference: "", institution_name: "", ...over });
const ama = { id: "u1", name: "Ama" };

test("money forms offer the accounts in use, and a default that is one of them", () => {
  const book = inUse({ accounts: [acc("b"), acc("z", { status: "closed" })], default_account_id: "b" });
  assert.deepEqual(book.accounts.map((a) => a.id), ["b"]);
  assert.equal(book.default_account_id, "b");
  assert.equal(inUse({ accounts: [acc("b")], default_account_id: "gone" }).default_account_id, null);
});

test("it says whose yes is needed, and nobody's when the money counts at once", () => {
  assert.equal(waitsFor(acc("a", { keeper: ama, may_move: false })), "Ama");
  assert.equal(waitsFor(acc("a", { keeper: ama, may_move: true })), null);
  assert.equal(waitsFor(acc("a", { may_move: true })), null);
  assert.equal(accountOption(acc("a", { keeper: ama })).label, "a (GHS, kept by Ama)");
});
