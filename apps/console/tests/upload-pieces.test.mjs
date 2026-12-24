import assert from "node:assert/strict";
import { test } from "node:test";
import { megabytes, nextPiece } from "../src/lib/uploadPieces.ts";

test("a file is covered exactly once, whatever its size", () => {
  for (const size of [1, 4, 5, 9, 12]) {
    let sent = 0;
    const seen = [];
    for (let p = nextPiece(sent, size, 4); p; p = nextPiece(sent, size, 4)) {
      seen.push(p);
      sent = p.to;
    }
    assert.equal(sent, size);
    assert.equal(seen.length, Math.ceil(size / 4));
  }
});

test("it carries on from what the server has", () => {
  assert.deepEqual(nextPiece(6, 10, 4), { from: 6, to: 10 });
  assert.equal(nextPiece(10, 10, 4), null);
});

test("sizes read in whole megabytes", () => {
  assert.equal(megabytes(68265102), "65 MB");
  assert.equal(megabytes(3), "1 MB");
});
