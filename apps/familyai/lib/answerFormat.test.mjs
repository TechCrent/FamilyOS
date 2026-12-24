import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { blocksOf, columnsOf, plainOf, runsOf } from "./answerFormat.ts";

const WEEKS = `You spent **GHS 67** on 8 bundles.

## By week
| Week | Bundles | Spent |
|---|---:|---:|
| 2 to 8 Nov | 1 | GHS 20 |
| 9 to 15 Nov | 2 | GHS 14 |
| **Total** | 3 | **GHS 34** |

- First thing
  - Under it
1) Step`;

const b = blocksOf(WEEKS);
assert.deepEqual(b.map((x) => x.kind), ["para", "heading", "table", "item", "item", "item"]);
assert.deepEqual(b[2].head, ["Week", "Bundles", "Spent"]);
assert.equal(b[2].rows.length, 3);
assert.deepEqual(b[2].numeric, [false, true, true]);
assert.equal(b[2].total, true);
assert.deepEqual(b.slice(3).map((x) => [x.mark, x.deep]), [["\u2022", false], ["\u2022", true], ["1.", false]]);
assert.deepEqual(columnsOf(b[2]), [11, 7, 6]);
assert.deepEqual(runsOf("You spent **GHS 67** now"), [
  { text: "You spent ", bold: false }, { text: "GHS 67", bold: true }, { text: " now", bold: false }]);

// No symbols are ever said or shown.
const said = plainOf(WEEKS);
assert.ok(!/[|*#]|---/.test(said), said);
assert.match(said, /2 to 8 Nov: Bundles 1, Spent GHS 20/);
assert.equal(plainOf("| Who | Owes |\n|---|---|\n| Ama | GHS 5 |"), "Ama: GHS 5");

// Short rows are filled, long ones cut, and a table that isn't one is just words.
assert.deepEqual(blocksOf("| A | B |\n|---|---|\n| 1 |\n| 1 | 2 | 3 |")[0].rows, [["1", ""], ["1", "2"]]);
assert.deepEqual(blocksOf("| only a line |"), [{ kind: "para", text: "only a line" }]);
assert.deepEqual(blocksOf("Plain words."), [{ kind: "para", text: "Plain words." }]);
assert.deepEqual(blocksOf(""), []);

// The three apps read answers the same way.
const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8").replace(/\r\n/g, "\n");
const mine = read("./answerFormat.ts");
assert.equal(read("../../family/lib/answerFormat.ts"), mine);
assert.equal(read("../../console/src/lib/answerFormat.ts"), mine);
console.log("answer format: ok");
