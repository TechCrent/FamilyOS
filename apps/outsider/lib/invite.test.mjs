import assert from "node:assert/strict";
import { inviteCode, openWhenSignedOut } from "./invite.ts";

// The code comes from a link anyone could craft: only the server's own shape gets through.
assert.equal(inviteCode("Xy3_-abcdefghijklmnopqrstuvwxyz012"), "Xy3_-abcdefghijklmnopqrstuvwxyz012");
assert.equal(inviteCode(["Xy3_-abcdefghijklmnopqrstuvwxyz012"]), "Xy3_-abcdefghijklmnopqrstuvwxyz012");
assert.equal(inviteCode("short"), null);
assert.equal(inviteCode("has spaces in it and is long enough"), null);
assert.equal(inviteCode("javascript:alert(1)//aaaaaaaaaaaaaa"), null);
assert.equal(inviteCode(undefined), null);
assert.equal(inviteCode("a".repeat(65)), null);

// Signed out, only sign-in and the invite screen are open.
assert.equal(openWhenSignedOut(undefined), true);
assert.equal(openWhenSignedOut("index"), true);
assert.equal(openWhenSignedOut("join"), true);
assert.equal(openWhenSignedOut("(tabs)"), false);
assert.equal(openWhenSignedOut("profile"), false);
console.log("invite ok");
