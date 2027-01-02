import assert from "node:assert/strict";
import { countCheck, draftBody, draftProblem, keptWords, movable, places, waitsFor } from "./accounts.ts";

const isAmount = (v) => /^\d+(\.\d{1,2})?$/.test(v.trim()) && Number(v) > 0;
const kofi = { id: "k", name: "Kofi" };
const bank = { id: "1", name: "Bank", account_type: "bank", status: "active", may_move: true, keeper: kofi };
const cash = { id: "3", name: "Cash", account_type: "cash", status: "active", may_move: false, keeper: { id: "a", name: "Ama" } };
const multi = { id: "2", name: "Ama's account", account_type: "multi", status: "active", may_move: false, keeper: { id: "a", name: "Ama" },
  places: [cash, { ...cash, id: "4", name: "MoMo", status: "closed" }] };

assert.deepEqual(places([bank, multi]).map((a) => a.name), ["Bank", "Ama's account, Cash"], "a multi-account's open places stand in for it");
assert.deepEqual(places([{ ...bank, status: "frozen" }]), []);
assert.deepEqual(movable([bank, multi]).map((a) => a.id), ["1"]);
assert.equal(waitsFor(bank), null);
assert.equal(waitsFor(cash), "Ama");
assert.equal(waitsFor({ ...cash, keeper: null }), null, "nobody keeps it, so nobody is waited for");

const draft = { name: "Fees", type: "bank", currency: "GHS", institution: "", opening: "", keeper: "k", places: [] };
assert.equal(draftProblem(draft, false, isAmount), null);
assert.match(draftProblem({ ...draft, keeper: "" }, false, isAmount), /who keeps/);
assert.equal(draftProblem({ ...draft, keeper: "" }, true, isAmount), null, "a personal book has no keepers");
assert.match(draftProblem({ ...draft, type: "other" }, false, isAmount), /where the money is kept/);
assert.match(draftProblem({ ...draft, type: "multi" }, false, isAmount), /at least one place/);
const place = { type: "cash", name: "", opening: "" };
assert.match(draftProblem({ ...draft, type: "multi", places: [place, place] }, false, isAmount), /different name/);
assert.match(draftProblem({ ...draft, type: "multi", places: [{ ...place, type: "other" }] }, false, isAmount), /marked Other/);
assert.equal(draftProblem({ ...draft, type: "multi", places: [place, { ...place, type: "bank", opening: "20" }] }, false, isAmount), null);

const sent = draftBody({ ...draft, type: "multi", opening: "50", places: [{ type: "other", name: " Pocket App ", opening: "5" }] }, "GHS");
assert.deepEqual(sent.places, [{ account_type: "other", name: "Pocket App", institution_name: "Pocket App", opening_balance: "5" }]);
assert.ok(!("opening_balance" in sent), "a multi-account holds nothing itself");

const bankPlace = draftBody({ ...draft, type: "multi", places: [{ type: "bank", name: "", opening: "", institution: " GCB " }] }, "GHS");
assert.equal(bankPlace.places[0].institution_name, "GCB", "a place's bank is kept, not only an Other place's name");
assert.equal(draftBody({ ...draft, type: "multi", places: [{ type: "cash", name: "", opening: "" }] }, "GHS").places[0].institution_name, "");

const rows = [{ account_id: "1", recorded: "100.00" }];
assert.deepEqual(countCheck(rows, {}), { differs: false, problem: null });
assert.deepEqual(countCheck(rows, { 1: "100" }), { differs: false, problem: null });
assert.equal(countCheck(rows, { 1: "90" }).differs, true);
assert.ok(countCheck(rows, { 1: "ninety" }).problem);
console.log("accounts ok");

// Held by a relative who doesn't use the app, and recorded by others.
const dads = { ...cash, keeper: { id: "p", name: "Dad" }, held_by: { id: "p", name: "Dad" }, recorders: [{ id: "a", name: "Ama" }, { id: "k", name: "Kofi" }], answers: "Ama or Kofi" };
assert.equal(waitsFor(dads), "Ama or Kofi", "the recorders answer, not Dad");
assert.equal(keptWords(dads), "Held by Dad · Recorded by Ama, Kofi");
assert.match(draftProblem({ ...draft, keeper: "", how: "relative", heldBy: "p", recorders: [] }, false, isAmount), /at least one/);
assert.deepEqual([draftBody({ ...draft, how: "relative", heldBy: "p", recorders: ["a"] }, "GHS")].map((x) => [x.held_by_id, x.recorder_ids, x.keeper_id])[0], ["p", ["a"], undefined]);
