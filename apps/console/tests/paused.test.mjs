import assert from "node:assert/strict";
import test from "node:test";
import { cleanCode, isPausedAnswer, SHUT_DOWN_WORD, showsPausedScreen, TURN_ON_WORD, wordMatches } from "../src/lib/paused.ts";

test("only a 503 with the service_paused code counts as paused", () => {
  const body = { error: { code: "service_paused", message: "Paused.", details: null } };
  assert.ok(isPausedAnswer(503, body));
  assert.ok(!isPausedAnswer(500, body));
  assert.ok(!isPausedAnswer(503, { error: { code: "server_error" } }));
  assert.ok(!isPausedAnswer(503, null));
  assert.ok(!isPausedAnswer(503, "service_paused"));
});

test("the typed words ignore case and spacing but not the words", () => {
  assert.ok(wordMatches("shut down", SHUT_DOWN_WORD));
  assert.ok(wordMatches("  SHUT   DOWN ", SHUT_DOWN_WORD));
  assert.ok(!wordMatches("SHUTDOWN", SHUT_DOWN_WORD));
  assert.ok(wordMatches("turn on", TURN_ON_WORD));
  assert.ok(!wordMatches("TURN ON", SHUT_DOWN_WORD));
});

test("authenticator codes lose spaces and dashes", () => {
  assert.equal(cleanCode("123 456"), "123456");
  assert.equal(cleanCode(" 12-34 56 "), "123456");
});

test("the Paused screen shows everywhere except the page that turns things back on", () => {
  assert.ok(showsPausedScreen("/command-centre"));
  assert.ok(showsPausedScreen("/login"));
  assert.ok(!showsPausedScreen("/paused"));
});
