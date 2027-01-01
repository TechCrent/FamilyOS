import assert from "node:assert/strict";
import test from "node:test";
import { waitingNote } from "../src/lib/appWaiting.ts";

const build = (version) => ({ version });
test("a new version with one file says which file it waits for", () => {
  assert.match(waitingNote({ waiting: { "arm64-v8a": build("3.3.0"), "armeabi-v7a": null } }), /3\.3\.0 is waiting for its 32-bit file/);
  assert.match(waitingNote({ waiting: { "arm64-v8a": null, "armeabi-v7a": build("3.3.0") } }), /its 64-bit file/);
});
test("nothing to say when no version waits, or when both files are in", () => {
  assert.equal(waitingNote({ waiting: { "arm64-v8a": null, "armeabi-v7a": null } }), null);
  assert.equal(waitingNote({ waiting: { "arm64-v8a": build("3.3.0"), "armeabi-v7a": build("3.3.0") } }), null);
});
