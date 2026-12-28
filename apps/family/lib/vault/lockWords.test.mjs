import assert from "node:assert/strict";
import { lockProblem } from "./lockWords.ts";
import { plainError } from "../plainError.ts";

const coded = (code) => Object.assign(new Error("Call to function 'VaultLock.open' has been rejected."), { code });
const native = new Error("Call to function 'ExpoSecureStore.getValueWithKeyAsync' has been rejected.\n→ Caused by: Could not decrypt the value for key 'x'");

assert.deepEqual(lockProblem(coded("ERR_CANCELLED")), { message: null, forget: false });
assert.equal(lockProblem(new Error("Call to function … Caused by: User canceled the authentication")).message, null);
assert.equal(lockProblem(coded("ERR_KEY_INVALID")).forget, true);
assert.equal(lockProblem(coded("ERR_NO_KEY")).forget, true);
assert.equal(lockProblem(native).forget, true);
assert.equal(lockProblem(coded("ERR_LOCKED_OUT")).forget, false);

// Whatever happens, no one reads the phone's own technical words.
for (const e of [native, new Error("anything"), null, ...["ERR_LOCK", "ERR_NO_LOCK", "ERR_SOFTWARE_KEY", "ERR_LOCKED_OUT", "ERR_KEY_INVALID", "ERR_NO_ACTIVITY"].map(coded)]) {
  const { message } = lockProblem(e);
  assert.ok(message && !/function|rejected|caused|ERR_|decrypt/i.test(message), message);
}

assert.equal(plainError(native), "Something went wrong. Try again.");
assert.equal(plainError(new Error("That passphrase is wrong.")), "That passphrase is wrong.");
assert.equal(plainError(new Error("This payment has failed. Ask the keeper.")), "This payment has failed. Ask the keeper.");
assert.equal(plainError("nope", "Fallback"), "Fallback");
console.log("vault lock words: ok");
