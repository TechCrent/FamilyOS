import assert from "node:assert/strict";
import { aliasFor, entryFor, outcome, parseEntries, promptWords, shouldOffer, signInView, withEntry, withoutEntry, MAX_PROMPT_FAILURES } from "./phoneLockLogic.ts";

const ama = { username: "ama", name: "Ama Mensah", lockId: "l1", alias: aliasFor("ama") };
const kofi = { username: "kofi", name: "Kofi", lockId: "l2", alias: aliasFor("kofi") };

// Each person on a phone has a key of their own.
assert.notEqual(aliasFor("ama"), aliasFor("kofi"));
assert.equal(aliasFor(" Ama "), aliasFor("ama"));

// A stored entry whose key name isn't its owner's is dropped, so one person's saved lock can never open another's.
const stored = JSON.stringify([ama, { ...kofi, alias: aliasFor("ama") }, { nonsense: true }]);
assert.deepEqual(parseEntries(stored).map((e) => e.username), ["ama"]);
assert.deepEqual(parseEntries("not json"), []);
assert.deepEqual(parseEntries(null), []);

assert.deepEqual(withEntry([ama], { ...ama, lockId: "new" }).map((e) => e.lockId), ["new"]);
assert.equal(withEntry([ama], kofi).length, 2);
assert.equal(withoutEntry([ama, kofi], "AMA").length, 1);
assert.equal(entryFor([ama, kofi], "Kofi").lockId, "l2");
assert.equal(entryFor([ama], "kofi"), null);
assert.equal(entryFor([ama], ""), null);

// The offer: once, after a password sign-in, with a lock on the phone, none yet, and nothing else in the way.
const ready = { pending: true, supported: true, hasLocalLock: false, alreadyOffered: false, signedIn: true, firstTime: false, twoStepBlocked: false };
assert.equal(shouldOffer(ready), true);
for (const k of ["pending", "supported", "signedIn"]) assert.equal(shouldOffer({ ...ready, [k]: false }), false, k);
for (const k of ["hasLocalLock", "alreadyOffered", "firstTime", "twoStepBlocked"]) assert.equal(shouldOffer({ ...ready, [k]: true }), false, k);

// The sign-in screen: the lock first when one is saved; the password with none, after a few failures, or by choice.
const plain = { chosen: null, failures: 0, passwordChosen: false };
assert.equal(signInView([], plain).view, "password");
assert.equal(signInView([ama], plain).view, "lock");
assert.equal(signInView([ama, kofi], { ...plain, chosen: "kofi" }).entry.username, "kofi");
assert.equal(signInView([ama, kofi], { ...plain, chosen: "nobody" }).entry.username, "ama");
assert.equal(signInView([ama], { ...plain, passwordChosen: true }).view, "password");
assert.equal(signInView([ama], { ...plain, failures: MAX_PROMPT_FAILURES }).view, "password");

// After the prompt or the server says no.
assert.equal(outcome({ code: "ERR_CANCELLED" }, 0).action, "quiet");
assert.equal(outcome({ code: "ERR_CANCELLED" }, 0).message, null);
assert.equal(outcome({ code: "ERR_CANCELLED" }, 2).action, "password");
assert.equal(outcome({ code: "ERR_LOCKED_OUT" }, 0).action, "password");
assert.equal(outcome({ code: "ERR_KEY_INVALID" }, 0).action, "forget");
assert.equal(outcome({ code: "ERR_NO_KEY" }, 0).action, "forget");
assert.equal(outcome({ code: "too_many_attempts" }, 0).action, "password");
assert.equal(outcome({ code: "mfa_required" }, 1).action, "code");
assert.equal(outcome({ code: "mfa_required" }, 1).failures, 1);
assert.equal(outcome({ code: "network_error" }, 1).failures, 1);
assert.equal(outcome({ code: "permission_denied", details: { forget: true } }, 0).action, "forget");
let o = outcome({ code: "permission_denied" }, 0);
assert.deepEqual([o.action, o.failures], ["again", 1]);
o = outcome({ code: "permission_denied" }, 1);
assert.deepEqual([o.action, o.failures], ["again", 2]);
o = outcome({ code: "permission_denied" }, 2);
assert.deepEqual([o.action, o.failures], ["password", 3]);
assert.equal(outcome(null, 0).action, "again");

// The prompt always says whose account it opens.
assert.match(promptWords("signin", "Ama Mensah").title, /Ama Mensah/);
assert.match(promptWords("unlock", "Ama Mensah").details, /Ama Mensah/);
assert.match(promptWords("enrol", "Ama Mensah").details, /Ama Mensah/);

console.log("phoneLockLogic: ok");
