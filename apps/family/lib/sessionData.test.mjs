import assert from "node:assert/strict";
import { parseStoredSession } from "./sessionData.ts";

assert.equal(parseStoredSession(null), null);
assert.equal(parseStoredSession(""), null);
assert.equal(parseStoredSession("not json"), null);
assert.equal(parseStoredSession(JSON.stringify({ token: "t", username: "ada" })), null, "unversioned is signed out");
assert.equal(parseStoredSession(JSON.stringify({ version: 2, token: "t", username: "ada" })), null);
assert.equal(parseStoredSession(JSON.stringify({ version: 1, token: "", username: "ada" })), null);
assert.equal(parseStoredSession(JSON.stringify({ version: 1, token: "t" })), null);
assert.deepEqual(parseStoredSession(JSON.stringify({ version: 1, token: "t", username: "ada", familyGroupId: "f1" })), {
  token: "t",
  username: "ada",
  familyGroupId: "f1",
});
assert.deepEqual(parseStoredSession(JSON.stringify({ version: 1, token: "t", username: "ada", familyGroupId: "" })), {
  token: "t",
  username: "ada",
  familyGroupId: null,
});

console.log("session data ok");
