import assert from "node:assert/strict";
import { byDate, matching } from "./history.ts";

const now = new Date(2026, 11, 19, 0, 30); // just after midnight: 40 minutes ago is yesterday
const item = (title, d) => ({ id: title, title, updated_at: d.toISOString(), expires_at: "", kind: "chat", outcome: "" });
const items = [item("a", new Date(2026, 11, 19, 0, 10)), item("b", new Date(2026, 11, 18, 23, 50)),
  item("c", new Date(2026, 11, 12, 8)), item("d", new Date(2026, 11, 11, 8))];
assert.deepEqual(byDate(items, now).map((g) => [g.title, g.items.length]),
  [["Today", 1], ["Yesterday", 1], ["Previous 7 days", 1], ["Earlier", 1]]);
assert.deepEqual(byDate([], now), []);
assert.deepEqual(matching([item("Timer for 10 minutes", now), item("What's due", now)], "10 TIMER").map((i) => i.title), ["Timer for 10 minutes"]);
console.log("history: all passed");
