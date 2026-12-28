import assert from "node:assert/strict";
import { photoPath, photosPath, queueLine, roomLeft, shrinkTo, toSend } from "./recordPhotos.ts";

assert.equal(photosPath("archive", "a1"), "/families/archive/a1/photos/");
assert.equal(photoPath("accounts", "s1", "p1"), "/families/accounts/s1/photos/p1/");
assert.equal(photoPath("accounts", "s1", "p1", "full"), "/families/accounts/s1/photos/p1/?size=full");
assert.equal(roomLeft(4, 3), 3);
assert.equal(roomLeft(9, 5), 0);
assert.deepEqual(shrinkTo(4000, 3000), { width: 2048 });
assert.deepEqual(shrinkTo(3000, 4000), { height: 2048 });
assert.equal(shrinkTo(1600, 1200), null);

const q = (state) => ({ key: state, uri: "u", caption: "", state });
assert.equal(queueLine([]), null);
assert.equal(queueLine([q("waiting")]), null);
assert.equal(queueLine([q("done"), q("sending"), q("waiting")]), "Adding photo 2 of 3…");
assert.equal(queueLine([q("done"), q("failed")]), "1 of 2 added. Try again for the rest.");
assert.equal(queueLine([q("done"), q("done")]), "All added");
assert.deepEqual(toSend([q("done"), q("failed"), q("waiting")]).map((x) => x.state), ["failed", "waiting"]);
console.log("ok");
