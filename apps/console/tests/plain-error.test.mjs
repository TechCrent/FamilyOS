import { test } from "node:test";
import assert from "node:assert/strict";
import { OFFLINE_TEXT, plainError } from "../src/lib/plainError.ts";

test("the server's own friendly messages are kept exactly", () => {
  for (const text of ["You don't have access to this.", "That amount is more than the fund holds.", "Request failed"]) {
    assert.equal(plainError(new Error(text)), text);
  }
});

test("technical text never reaches people", () => {
  for (const text of ["x is not a function", "Unexpected token < in JSON at position 0", "Cannot read properties of undefined (reading 'a')", "JSON.parse: unexpected end of data", "TypeError: foo"]) {
    assert.equal(plainError(new Error(text)), "Something went wrong. Try again.");
  }
  assert.equal(plainError(new Error("Unexpected token"), "Could not save."), "Could not save.");
});

test("a dropped connection reads as one sentence", () => {
  for (const text of ["Failed to fetch", "NetworkError when attempting to fetch resource.", "Load failed"]) {
    assert.equal(plainError(new Error(text)), OFFLINE_TEXT);
  }
});

test("empty or odd failures use the fallback", () => {
  assert.equal(plainError(undefined), "Something went wrong. Try again.");
  assert.equal(plainError(new Error("  ")), "Something went wrong. Try again.");
  assert.equal(plainError(null, "Nope."), "Nope.");
});
