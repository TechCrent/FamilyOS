import test from "node:test";
import assert from "node:assert/strict";
import {
  canOfferSend, canTakeBack, confirmProblem, declineProblem, forPlace, isDuplicate, onlyOne, 
  sendBody, sendProblem, sentAmount, sentTone, 
} from "../src/lib/submissions.ts";

const sub = (o = {}) => ({ id: "s1", status: "waiting", direction: "in", amount: "250", currency: "GHS", date: "2026-12-01", description: "Rent", place: { kind: "property", id: "p1", name: "House" }, can: {}, ...o });

test("money in is green with +, money out red with minus, and nothing recorded is neutral", () => {
  assert.equal(sentTone(sub({ status: "recorded" })), "in");
  assert.equal(sentTone(sub({ status: "recorded", direction: "out" })), "out");
  for (const status of ["waiting", "declined", "withdrawn"]) assert.equal(sentTone(sub({ status })), "move", status);
});

test("an amount is hidden until shown, and hiding gives away nothing", () => {
  assert.equal(sentAmount(sub({ status: "recorded" }), true), "+GHS 250.00");
  assert.equal(sentAmount(sub({ status: "recorded", direction: "out" }), true), "\u2212GHS 250.00");
  assert.equal(sentAmount(sub({ status: "waiting" }), true), "GHS 250.00");
  assert.equal(sentAmount(sub({ status: "recorded" }), false), "GHS *****");
  assert.equal(sentAmount(sub({ status: "recorded", direction: "out" }), false), "GHS *****");
  assert.equal(sentAmount(sub({ amount: null }), true), "Hidden");
});

test("Take it back comes only from the server's flag", () => {
  assert.equal(canTakeBack(sub({ can: { withdraw: true } })), true);
  assert.equal(canTakeBack(sub({ can: { withdraw: false } })), false);
  assert.equal(canTakeBack(sub({ can: undefined })), false);
});

test("a place's own list, and who can be sent for", () => {
  const list = [sub(), sub({ id: "s2", place: { kind: "business", id: "p1", name: "Shop" } }), sub({ id: "s3", place: { kind: "property", id: "p2", name: "Barn" } })];
  assert.deepEqual(forPlace(list, "property", "p1").map((s) => s.id), ["s1"]);
  assert.equal(canOfferSend({ kind: "property", id: "p1", has_book: true, can_set_up: false }, false), true);
  assert.equal(canOfferSend({ kind: "property", id: "p1", has_book: true }, true), false, "recorded directly, no need to send");
  assert.equal(canOfferSend({ kind: "property", id: "p1", has_book: false, can_set_up: true }, false), false, "the console never sets up a book");
  assert.equal(canOfferSend(undefined, false), false);
});

test("what is sent is checked and shaped", () => {
  assert.ok(sendProblem({ amount: "", date: "2026-12-01", description: "x" }));
  assert.ok(sendProblem({ amount: "0", date: "2026-12-01", description: "x" }));
  assert.ok(sendProblem({ amount: "5", date: "", description: "x" }));
  assert.ok(sendProblem({ amount: "5", date: "2026-12-01", description: " " }));
  assert.equal(sendProblem({ amount: "5.50", date: "2026-12-01", description: "x" }), null);
  assert.deepEqual(sendBody("property", "p1", { direction: "out", amount: "5.50", date: "2026-12-01", description: " Gate " }),
    { target_type: "property", target_id: "p1", direction: "out", amount: "5.50", date: "2026-12-01", description: "Gate" });
});

test("confirm preselects the only account or category, and needs both", () => {
  assert.equal(onlyOne([{ id: "a1" }]), "a1");
  assert.equal(onlyOne([{ id: "a1" }, { id: "a2" }]), "");
  assert.equal(onlyOne([]), "");
  assert.ok(confirmProblem("", "c1"));
  assert.ok(confirmProblem("a1", ""));
  assert.equal(confirmProblem("a1", "c1"), null);
  assert.ok(declineProblem("  "));
  assert.equal(declineProblem("Not ours"), null);
  assert.equal(isDuplicate({ code: "possible_duplicate" }), true);
  assert.equal(isDuplicate(new Error("x")), false);
});

