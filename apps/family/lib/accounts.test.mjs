import assert from "node:assert/strict";
import { countCheck, draftBody, draftProblem, movable, openOnes, waitsFor } from "./accounts.ts";

const isAmount = (v) => /^\d+(\.\d{1,2})?$/.test(v.trim()) && Number(v) > 0;
const kofi = { id: "k", name: "Kofi" };
const bank = { id: "1", name: "Bank", account_type: "bank", status: "active", may_move: true, keeper: kofi };
const cash = { id: "3", name: "Cash", account_type: "cash", status: "active", may_move: false, keeper: { id: "a", name: "Ama" } };

assert.deepEqual(openOnes([bank, { ...cash, status: "closed" }]).map((a) => a.name), ["Bank"]);
assert.deepEqual(openOnes([{ ...bank, status: "frozen" }]), []);
assert.deepEqual(movable([bank, cash]).map((a) => a.id), ["1"]);
assert.equal(waitsFor(bank), null);
assert.equal(waitsFor(cash), "Ama");
assert.equal(waitsFor({ ...cash, keeper: null }), null, "nobody keeps it, so nobody is waited for");

const draft = { name: "Fees", type: "bank", currency: "GHS", institution: "", opening: "", keeper: "k" };
assert.equal(draftProblem(draft, false, isAmount), null);
assert.match(draftProblem({ ...draft, keeper: "" }, false, isAmount), /who keeps/);
assert.equal(draftProblem({ ...draft, keeper: "" }, true, isAmount), null, "a personal book has no keepers");
assert.match(draftProblem({ ...draft, type: "other" }, false, isAmount), /where the money is kept/);
const sent = draftBody({ ...draft, opening: " 50 " }, "GHS");
assert.equal(sent.opening_balance, "50");
assert.equal(sent.keeper_id, "k");

const rows = [{ account_id: "1", recorded: "100.00" }];
assert.deepEqual(countCheck(rows, {}), { differs: false, problem: null });
assert.deepEqual(countCheck(rows, { 1: "100" }), { differs: false, problem: null });
assert.equal(countCheck(rows, { 1: "90" }).differs, true);
assert.ok(countCheck(rows, { 1: "ninety" }).problem);
console.log("accounts ok");
