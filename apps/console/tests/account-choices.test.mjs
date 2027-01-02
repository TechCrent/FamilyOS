import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { accountChoices } from "../src/lib/accountChoices.ts";
import { inPlaces } from "../src/lib/fundAccounts.ts";

test("a multi-account is offered as a whole, then each account inside it", () => {
  assert.deepEqual(accountChoices([{ id: "k", name: "Ama's Keep", places: [{ id: "g", name: "Bank" }, { id: "p", name: "Pension" }] }, { id: "c", name: "Cash", places: [] }]), [
    { id: "k", label: "Ama's Keep (all)" }, { id: "g", label: "Bank, in Ama's Keep" }, { id: "p", label: "Pension, in Ama's Keep" }, { id: "c", label: "Cash" }]);
  assert.deepEqual(accountChoices(null), []);
});

test("the family app and the console offer the same choices", () => {
  const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8").replace(/\r/g, "");
  assert.equal(read("../src/lib/accountChoices.ts"), read("../../family/lib/accountChoices.ts"));
});

test("a book opened for the money forms still offers the whole multi-account to filter by", () => {
  const bank = { id: "g", name: "Bank", status: "active", parent_id: "k" };
  const d = inPlaces({ accounts: [{ id: "k", name: "Ama's Keep", status: "active", account_type: "multi", places: [bank] }], default_account_id: null });
  assert.deepEqual(d.accounts.map((a) => a.name), ["Ama's Keep, Bank"]);
  assert.deepEqual(accountChoices(d.all_accounts).map((c) => c.label), ["Ama's Keep (all)", "Bank, in Ama's Keep"]);
});
