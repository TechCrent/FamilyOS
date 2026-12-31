import assert from "node:assert/strict";
import { afterLock, LOCK_NEEDED } from "./lockNeeded.ts";

const refusal = (code) => Object.assign(new Error("Unlock FamilyAI first."), { code });
const after = async (codes, unlock) => {
  let ran = 0;
  const out = await afterLock(async () => { const c = codes[ran++]; if (c) throw refusal(c); return "started"; }, unlock)
    .catch((e) => e.code);
  return [out, ran];
};
let asked = 0;
const yes = async () => { asked++; return true; };

assert.deepEqual(await after([null], yes), ["started", 1]);
assert.equal(asked, 0); // nothing asked when it isn't locked
assert.deepEqual(await after([LOCK_NEEDED, null], yes), ["started", 2]);
assert.deepEqual(await after([LOCK_NEEDED, LOCK_NEEDED], yes), [LOCK_NEEDED, 2]); // never round and round
assert.deepEqual(await after(["validation_error"], yes), ["validation_error", 1]);
assert.equal(asked, 2);
assert.deepEqual(await after([LOCK_NEEDED, null], async () => false), [LOCK_NEEDED, 1]); // no lock on this phone
await assert.rejects(afterLock(async () => { throw refusal(LOCK_NEEDED); }, async () => { throw new Error("cancelled"); }), /cancelled/);
console.log("lockNeeded: all passed");
