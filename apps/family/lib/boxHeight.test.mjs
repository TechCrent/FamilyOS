import assert from "node:assert/strict";
import { boxMaxHeight } from "./boxHeight.ts";

const base = { fontSize: 15, padding: 26, fontScale: 1, windowHeight: 800 };
assert.equal(boxMaxHeight(base), Math.round(21 * 6 + 26), "six lines of text plus padding");
assert.ok(boxMaxHeight({ ...base, fontScale: 1.3 }) > boxMaxHeight(base), "bigger system text makes it taller");
assert.equal(boxMaxHeight({ ...base, windowHeight: 300 }), 105, "a short window caps it");
assert.equal(boxMaxHeight({ ...base, windowHeight: 100 }), Math.round(21 * 2 + 26), "never under two lines");
console.log("boxHeight ok");
