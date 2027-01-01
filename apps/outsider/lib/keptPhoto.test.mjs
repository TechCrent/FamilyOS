import assert from "node:assert/strict";
import { belongs, newestSince, NOTE_KEPT_MS, photoIn, readKept, readNote } from "./keptPhotoLogic.ts";

const note = { key: "docs:Property:1", label: "Palm House", place: "/property/1", user: "kwame", at: 1000 };
const photo = { uri: "file:///p.jpg", width: 10, height: 20 };

assert.deepEqual(readNote(JSON.stringify(note)), note);
for (const bad of [null, "", "{", "null", "{}", JSON.stringify({ ...note, at: "x" })]) assert.equal(readNote(bad), null);

assert.equal(photoIn([{ canceled: false, assets: [photo] }]), photo);
assert.equal(photoIn({ canceled: false, assets: [photo] }), photo, "one result, not in a list");
assert.equal(photoIn([{ code: "ERR" }, { canceled: false, assets: [photo] }]), photo);
for (const none of [null, undefined, [], [{ canceled: true, assets: null }], [{ code: "ERR" }], [{ canceled: false, assets: [] }]]) assert.equal(photoIn(none), null);

assert.deepEqual(readKept(JSON.stringify({ note, photo })), { note, photo });
for (const bad of [null, "{", "null", "{}", JSON.stringify({ note }), JSON.stringify({ photo }), JSON.stringify({ note, photo: {} })]) assert.equal(readKept(bad), null);

const files = [{ uri: "before", size: 9, at: 500 }, { uri: "first", size: 9, at: 1500 }, { uri: "photo", size: 9, at: 2000 }, { uri: "empty", size: 0, at: 3000 }];
assert.equal(newestSince(files, 1000), "photo");
assert.equal(newestSince(files, 2500), null, "the camera was closed without a photo");
assert.equal(newestSince([], 0), null);

assert.equal(belongs(note, "kwame", 2000), true);
assert.equal(belongs(note, "ada", 2000), false, "never handed to someone else on the same phone");
assert.equal(belongs(note, null, 2000), false);
assert.equal(belongs(note, "kwame", 1000 + NOTE_KEPT_MS), false);
assert.equal(belongs(note, "kwame", 500), false);
console.log("keptPhoto ok");
