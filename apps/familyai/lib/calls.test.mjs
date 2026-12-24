import assert from "node:assert/strict";
import { callsToSend } from "./calls.ts";

const now = Date.now();
const log = [
  { name: "Kofi Mensah", number: "+233244000000", kind: "incoming", at: now - 1000, seconds: 95 },
  { name: "", number: "0244000000", kind: "missed", at: now, seconds: 0 },
  { name: "Ama Owusu", number: "0551234567", kind: "outgoing", at: now - 2000, seconds: 30 },
];
const q = (who, kind = "any") => ({ from: "2026-12-01", to: "2026-12-19", who, kind });

assert.deepEqual(callsToSend(log, q("")).map((c) => c.kind), ["missed", "incoming", "outgoing"]);
assert.deepEqual(callsToSend(log, q("kofi")).map((c) => c.name), ["Kofi Mensah"]);
assert.deepEqual(callsToSend(log, q("024 400 0000")).map((c) => c.kind), ["missed", "incoming"]); // same number
assert.deepEqual(callsToSend(log, q("", "outgoing")).map((c) => c.name), ["Ama Owusu"]);
assert.deepEqual(callsToSend(log, q("Yaw")), []);
assert.equal(callsToSend(Array.from({ length: 300 }, (_, i) => ({ ...log[0], at: i })), q("")).length, 50);

console.log("calls: all passed");
