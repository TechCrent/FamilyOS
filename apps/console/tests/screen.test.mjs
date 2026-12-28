import assert from "node:assert/strict";
import test from "node:test";
import { askContext, screenOf } from "../src/lib/screen.ts";

test("each console page has its own screen name", () => {
  assert.equal(screenOf("/command-centre"), "home");
  assert.equal(screenOf("/command-centre/finance"), "finance");
  assert.equal(screenOf("/command-centre/circle/people/"), "circle/people");
});

test("the open record goes with the question", () => {
  assert.deepEqual(askContext("/command-centre/members", "?id=7&section=people"),
    { screen: "members", area: "family", type: "Person", id: "7" });
  assert.deepEqual(askContext("/command-centre/property", ""), { screen: "property", area: "properties" });
});

test("an id on a page that opens no record is left out", () => {
  assert.deepEqual(askContext("/command-centre/tasks", "?id=7"), { screen: "tasks", area: "tasks" });
});
