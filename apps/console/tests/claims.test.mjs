import test from "node:test";
import assert from "node:assert/strict";
import { claimsNote, claimWaitingFor } from "../src/lib/claims.ts";

const people = [{ id: "1", name: "Ada" }, { id: "2", name: "Kofi" }];
const claim = (o = {}) => ({ status: "submitted", claimant: "esi", claimant_name: "Esi", ...o });

test("the console is told it doesn't approve, not that the claim is its own", () => {
  assert.equal(claimsNote(false, people), "The console doesn't approve claims.");
  assert.match(claimsNote(false, []), /no approver yet/);
  assert.match(claimsNote(true, people), /your own claims/);
});

test("a waiting claim names who can answer it", () => {
  assert.equal(claimWaitingFor(claim(), people), "Waiting for Ada or Kofi");
  assert.equal(claimWaitingFor(claim({ status: "disputed" }), people), "Waiting for Ada or Kofi");
});

test("an approver's own claim never waits for them", () => {
  assert.equal(claimWaitingFor(claim({ claimant: "ada", claimant_name: "Ada" }), people), "Waiting for Kofi");
  assert.equal(claimWaitingFor(claim({ claimant: "ada", claimant_name: "Ada" }), [people[0]]), "Needs another approver");
});

test("nothing is said once it's decided, or when nobody can approve", () => {
  for (const status of ["approved", "rejected", "cancelled"]) assert.equal(claimWaitingFor(claim({ status }), people), "");
  assert.equal(claimWaitingFor(claim(), []), "");
});
