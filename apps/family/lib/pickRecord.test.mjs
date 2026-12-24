import assert from "node:assert/strict";
import { pickRecord } from "./pickRecord.ts";

const list = [{ id: "a", title: "Mine" }];
assert.deepEqual(pickRecord(undefined, "a"), { state: "loading" }, "the list hasn't arrived: still loading");
assert.deepEqual(pickRecord(list, "a"), { state: "found", record: list[0] }, "in the list: show it");
assert.deepEqual(pickRecord(list, "b"), { state: "missing" }, "the list arrived without it: say so, don't spin forever");
console.log("pickRecord ok");
