import assert from "node:assert/strict";
import { canOpen, safeFilename, sizeText } from "./documents.ts";

assert.equal(sizeText(120), "120 bytes");
assert.equal(sizeText(2048), "2 KB");
assert.equal(sizeText(2.5 * 1024 * 1024), "2.5 MB");
assert.equal(sizeText(null), "");

assert.equal(safeFilename("../../etc/passwd"), ".._.._etc_passwd");
assert.equal(safeFilename("Deed: plot 4?.pdf"), "Deed_ plot 4_.pdf");
assert.equal(safeFilename("   "), "document");

assert.ok(canOpen("clean"));
assert.ok(canOpen(undefined));
assert.ok(!canOpen("infected"));
assert.ok(!canOpen("pending"));

console.log("documents ok");
