import assert from "node:assert/strict";
import { authenticatorVisible, entryMode, includeAuthenticator } from "./signInFlow.ts";

assert.equal(entryMode(false), "sync");
assert.equal(entryMode(true), "password");
assert.equal(authenticatorVisible(false), false);
assert.equal(authenticatorVisible(true), true);
assert.equal(includeAuthenticator(false, "123456"), undefined);
assert.equal(includeAuthenticator(true, "123456"), "123456");

console.log("sign-in flow ok");
