import assert from "node:assert/strict";
import { buildItem, maskExpiry, hmacSha1, ITEM_TYPES, listHint, matches, parseTags, parseTotp, readValues, sha1, tagsInUse, totpCode, typeOf } from "./items.ts";

const hex = (b) => Buffer.from(b).toString("hex");
const enc = (s) => new TextEncoder().encode(s);
const T = Object.fromEntries(ITEM_TYPES.map((t) => [t.id, t]));

// SHA-1 (FIPS 180 examples) and HMAC-SHA1 (RFC 2202 case 2).
assert.equal(hex(sha1(enc("abc"))), "a9993e364706816aba3e25717850c26c9cd0d89d");
assert.equal(hex(sha1(enc(""))), "da39a3ee5e6b4b0d3255bfef95601890afd80709");
assert.equal(hex(sha1(enc("abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"))), "84983e441c3bd26ebaae4aa1f95129e5e54670f1");
assert.equal(hex(hmacSha1(enc("Jefe"), enc("what do ya want for nothing?"))), "effcdf6ae5eb2fa2d27416d5f184df9c259a7c79");

// TOTP, RFC 6238 appendix B (SHA-1, 8 digits). Secret "12345678901234567890" in base32.
const rfc = parseTotp("otpauth://totp/x?secret=GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ&digits=8");
assert.equal(totpCode(rfc, 59_000).code, "94287082");
assert.equal(totpCode(rfc, 1111111109_000).code, "07081804");
assert.equal(totpCode(rfc, 20000000000_000).code, "65353130");
assert.equal(totpCode(rfc, 59_000).secondsLeft, 1);
const plain = parseTotp("gezd gnbv gy3t qojq gezd gnbv gy3t qojq");
assert.equal(totpCode(plain, 59_000).code, "287082", "a typed setup key, 6 digits by default");
assert.ok("error" in parseTotp("not a key!"));
assert.ok("error" in parseTotp("otpauth://totp/x?secret=GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ&algorithm=SHA256"));

// Building items: list fields go in the details, the rest in the contents; hints never leak secrets.
const card = buildItem(T.card, " Visa ", { cardholder: "Ada", number: "4111 1111 1111 1234", cvv: "123", pin: "", expiry: "09/29" }, ["bank"]);
assert.equal(card.category, "card");
assert.deepEqual(card.meta, { title: "Visa", type: "card", hint: "•••• 1234", tags: ["bank"] });
assert.deepEqual(card.payload, { cardholder: "Ada", number: "4111 1111 1111 1234", cvv: "123", expiry: "09/29" });
assert.ok(!JSON.stringify(card.meta).includes("123\""), "no CVV in the list details");
const momo = buildItem(T.bank_account, "MoMo", { provider: "MTN MoMo", account_number: "0241234567", pin: "4321" }, []);
assert.equal(momo.meta.provider, "MTN MoMo");
assert.equal(momo.meta.hint, "MTN MoMo · •••• 4567");
assert.equal(momo.payload.pin, "4321");
const login = buildItem(T.login, "Gmail", { username: "ada@example.com", password: "pw", totp: "GEZDGNBVGY3TQOJQ" }, []);
assert.equal(login.meta.username, "ada@example.com");
assert.equal(login.payload.password, "pw");
assert.equal(login.payload.totp, "GEZDGNBVGY3TQOJQ", "the authenticator key stays in the contents");
assert.ok(!("tags" in login.meta), "no empty tag list");

// Items saved before types existed open with nothing lost.
const oldLogin = { title: "Bank app", username: "ada" };
assert.equal(typeOf(oldLogin, "login").id, "login");
assert.deepEqual(readValues(typeOf(oldLogin, "login"), oldLogin, { password: "s3cret", notes: "n" }), { username: "ada", password: "s3cret", notes: "n" });
assert.equal(listHint(oldLogin), "ada");
const oldNote = { title: "Safe" };
assert.deepEqual(readValues(typeOf(oldNote, "note"), oldNote, { password: "code 1234", notes: "behind the painting" }), { text: "code 1234\n\nbehind the painting" });
assert.deepEqual(readValues(typeOf(oldNote, "card"), oldNote, { password: "4111" }), { number: "4111" });
assert.equal(typeOf({}, "something-new").id, "other");
// A round trip through buildItem and readValues.
assert.deepEqual(readValues(T.bank_account, momo.meta, momo.payload), { provider: "MTN MoMo", account_number: "0241234567", pin: "4321" });

// Search and tags.
const item = { title: "Gmail", hint: "ada@example.com", tags: ["Work", "email"], typeId: "login", typeLabel: "Login" };
assert.ok(matches(item, "", "", ""));
assert.ok(matches(item, "gma ada", "", ""));
assert.ok(matches(item, "work", "", ""), "words match tags");
assert.ok(matches(item, "", "work", "login"), "a chosen tag ignores case");
assert.ok(!matches(item, "", "family", ""));
assert.ok(!matches(item, "", "", "card"));
assert.ok(!matches(item, "bank", "", ""));
assert.deepEqual(tagsInUse([["Work", "email"], ["work", "Bank"], undefined]), ["Bank", "email", "Work"]);
assert.deepEqual(parseTags(" bank, family ,, "), ["bank", "family"]);

assert.equal(maskExpiry("0929"), "09/29");
assert.equal(maskExpiry("09/2"), "09/2");
assert.equal(maskExpiry("0"), "0");
assert.equal(maskExpiry("09/29x1"), "09/29");

console.log("vault items: ok");
