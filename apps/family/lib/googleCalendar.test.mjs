import assert from "node:assert/strict";
import test from "node:test";
import { destinationWords, stateWords, syncedWords } from "./googleCalendar.ts";

const on = { available: true, state: "on", last_synced_at: null, problem: false, default_calendar: null, calendars: [] };

test("when it last copied", () => {
  assert.equal(syncedWords(null, () => "x"), "Not synced yet");
  assert.equal(syncedWords("2026-01-01T00:00:00Z", () => "2 minutes ago"), "Synced 2 minutes ago");
});

test("where new events go", () => {
  assert.equal(destinationWords(null), "My personal calendar");
  assert.equal(destinationWords({ id: "1", name: "Family" }), "Family");
});

test("the one line says the most important thing", () => {
  assert.equal(stateWords({ ...on, state: "needs_reconnect" }, () => "x"), "Needs connecting again");
  assert.equal(stateWords({ ...on, problem: true }, () => "x"), "Google is busy. Trying again soon.");
  assert.equal(stateWords(on, () => "x"), "Not synced yet");
});
