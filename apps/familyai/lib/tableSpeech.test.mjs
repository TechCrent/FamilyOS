import assert from "node:assert/strict";
import { blocksOf } from "./answerFormat.ts";
import { sayTable } from "./tableSpeech.ts";

const table = (text) => blocksOf(text)[0];

// The owner's own example, from the headings alone.
const visits = table("| Date | Age | Time | End |\n|---|---|---|---|\n| 2024 | 14 | 8:30 | 10:30 |\n| 2025 | 15 | 9:00 | - |");
assert.deepEqual(sayTable(visits), [
  "Here's a table with two entries, showing the date, age, time and end.",
  "For the first one, the date was 2024, the person was 14, the time was 8:30 and it ended at 10:30.",
  "For the last one, the date was 2025, the person was 15 and the time was 9:00.",
]);

// With the AI's own sentences: they take turns, and an empty cell's words are left out.
assert.deepEqual(sayTable(visits, { about: "These are Kofi's two visits", rows: [
  "For the {nth} one, the date was {Date}. He was {Age}, it began at {time}, and it ended at {End}.",
  "In {Date} he was {Age}, and it ran from {Time}, until {End}."], total: "" }), [
  "These are Kofi's two visits.",
  "For the first one, the date was 2024. He was 14, it began at 8:30, and it ended at 10:30.",
  "In 2025 he was 15, and it ran from 9:00.",
]);

const weeks = table("| Week | Bundles | Spent |\n|---|---|---|\n| 2 to 8 Nov | 1 | GHS 20 |\n| 9 to 15 Nov | 2 | GHS 14 |\n| **Total** | **3** | **GHS 34** |");
assert.deepEqual(sayTable(weeks, { about: "Here's what you spent in each of the two weeks.", rows: ["From {Week} you spent {Spent} on {Bundles} bundles."],
  total: "Altogether, that's {Spent} on {Bundles} bundles." }), [
  "Here's what you spent in each of the two weeks.",
  "From 2 to 8 Nov you spent GHS 20 on 1 bundle.",
  "From 9 to 15 Nov you spent GHS 14 on 2 bundles.",
  "Altogether, that's GHS 34 on 3 bundles.",
]);
// A pattern naming a column that isn't there isn't used.
assert.equal(sayTable(weeks, { about: "", rows: ["On {Day} you spent {Spent}."], total: "" })[1], "For 2 to 8 Nov, the bundles are 1 and the spent is GHS 20.");

const owes = table("| Who | Owes |\n|---|---|\n| Ama | GHS 5 |\n| Total | GHS 5 |");
assert.equal(sayTable(owes).at(-1), "That makes GHS 5 in all.");

// A long one stops, and says so.
const long = table(`| Name | Age |\n|---|---|\n${Array.from({ length: 20 }, (_, i) => `| P${i}aa | ${i} |`).join("\n")}`);
assert.equal(sayTable(long).length, 12);
assert.equal(sayTable(long).at(-1), "There are 10 more, which are on your screen.");
console.log("table speech: ok");
