// The lock-screen words are made from a copy of the notice. Made from the notice itself, it ended up holding itself and the app
// closed each time one arrived with the phone open. Android's own classes can't run here, so this reads the code.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const at = (app) => readFileSync(new URL(`../../${app}/modules/quiet-lock/android/src/main/java/expo/modules/quietlock/QuietLockService.kt`, import.meta.url), "utf8");
const family = at("family");
const plain = family.slice(family.indexOf("private fun plain("));
assert.match(plain, /recoverBuilder\(context, built\.clone\(\)\)/);
assert.equal(at("outsider"), family, "Circle has the same file");
console.log("quietLock ok");
