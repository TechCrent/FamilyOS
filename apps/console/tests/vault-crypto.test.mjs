// D12 vault client cryptography (design Â§5, Â§11). Run: npm run test:vault
import assert from "node:assert/strict";
import { test } from "node:test";

import { readFileSync } from "node:fs";
import sodium from "libsodium-wrappers-sumo";

import * as v from "../src/lib/vault/core.ts";

await sodium.ready;
const s = sodium;
// Fast parameters for most tests; one test uses the real ones.
const FAST = { opslimit: 1, memlimit: 8 * 1024 * 1024 };
const hex = (h) => s.from_hex(h.replace(/\s+/g, ""));

test("XChaCha20-Poly1305 matches the published test vector (draft-irtf-cfrg-xchacha A.3.1)", () => {
  const plaintext = new TextEncoder().encode(
    "Ladies and Gentlemen of the class of '99: If I could offer you only one tip for the future, sunscreen would be it.",
  );
  const ad = hex("50515253c0c1c2c3c4c5c6c7");
  const key = hex("808182838485868788898a8b8c8d8e8f909192939495969798999a9b9c9d9e9f");
  const nonce = hex("404142434445464748494a4b4c4d4e4f5051525354555657");
  const expected =
    "bd6d179d3e83d43b9576579493c0e939572a1700252bfaccbed2902c21396cbb" +
    "731c7f1b0b4aa6440bf3a82f4eda7e39ae64c6708c54c216cb96b72e1213b452" +
    "2f8c9ba40db5d945b11b69b982c1bb9e3f3fac2bc369488f76b2383565d3fff9" +
    "21f9664c97637da9768812f615c68b13b52e" +
    "c0875924c1c7987947deafd8780acf49";
  const ct = s.crypto_aead_xchacha20poly1305_ietf_encrypt(plaintext, ad, null, nonce, key);
  assert.equal(s.to_hex(ct), expected);
});

test("passphrase and recovery key both unlock the same private key; wrong ones don't", () => {
  const { keyset, keys, recoveryKey } = v.createKeyset(s, "correct horse battery staple", FAST);
  assert.deepEqual(v.unlockWithPassphrase(s, keyset, "correct horse battery staple").privateKey, keys.privateKey);
  assert.deepEqual(v.unlockWithRecoveryKey(s, keyset, recoveryKey).privateKey, keys.privateKey);
  assert.deepEqual(v.unlockWithRecoveryKey(s, keyset, recoveryKey.toLowerCase().replaceAll("-", " ")).privateKey, keys.privateKey);
  assert.throws(() => v.unlockWithPassphrase(s, keyset, "correct horse battery stapler"), v.VaultCryptoError);
  const other = v.createKeyset(s, "x", FAST).recoveryKey;
  assert.throws(() => v.unlockWithRecoveryKey(s, keyset, other), v.VaultCryptoError);
});

test("what leaves the device contains no passphrase, private key or recovery key", () => {
  const { keyset, keys, recoveryKey } = v.createKeyset(s, "my secret passphrase", FAST);
  const sent = JSON.stringify(keyset);
  assert.ok(!sent.includes("my secret passphrase"));
  assert.ok(!sent.includes(s.to_base64(keys.privateKey, s.base64_variants.ORIGINAL)));
  assert.ok(!sent.toUpperCase().includes(recoveryKey.replaceAll("-", "").slice(0, 12)));
  assert.equal(Object.keys(keyset).sort().join(","), "kdf,passphrase_wrap,passphrase_wrap_nonce,public_key,recovery_wrap,recovery_wrap_nonce");
});

test("recovery key format round-trips: 52 characters in 13 groups", () => {
  const bytes = s.randombytes_buf(32);
  const text = v.formatRecoveryKey(bytes);
  assert.equal(text.split("-").length, 13);
  assert.deepEqual(v.parseRecoveryKey(text), bytes);
  assert.throws(() => v.parseRecoveryKey("ABCD-EFGH"), v.VaultCryptoError);
});

test("changing the passphrase keeps the same key pair", () => {
  const { keyset, keys } = v.createKeyset(s, "old passphrase", FAST);
  const changed = { ...keyset, ...v.newPassphraseWrap(s, "new passphrase", keys, FAST) };
  assert.deepEqual(v.unlockWithPassphrase(s, changed, "new passphrase").privateKey, keys.privateKey);
  assert.throws(() => v.unlockWithPassphrase(s, changed, "old passphrase"), v.VaultCryptoError);
});

test("a replacement recovery kit works and the old one stops working", () => {
  const { keyset, keys, recoveryKey: oldKit } = v.createKeyset(s, "p", FAST);
  const { body, recoveryKey: newKit } = v.newRecoveryWrap(s, keys);
  const replaced = { ...keyset, ...body };
  assert.deepEqual(v.unlockWithRecoveryKey(s, replaced, newKit).privateKey, keys.privateKey);
  assert.throws(() => v.unlockWithRecoveryKey(s, replaced, oldKit), v.VaultCryptoError);
});

test("a device key unlocks the same private key; a different device key doesn't", () => {
  const { keyset, keys } = v.createKeyset(s, "p", FAST);
  const deviceKey = v.newDeviceKey(s);
  const wrap = v.newDeviceWrap(s, keys, deviceKey);
  assert.deepEqual(v.unlockWithDeviceKey(s, keyset, wrap, deviceKey).privateKey, keys.privateKey);
  assert.throws(() => v.unlockWithDeviceKey(s, keyset, wrap, v.newDeviceKey(s)), v.VaultCryptoError);
  // A device wrap can't stand in for the passphrase wrap.
  assert.throws(
    () => v.unlockWithPassphrase(s, { ...keyset, passphrase_wrap_nonce: wrap.nonce, passphrase_wrap: wrap.wrapped }, "p"),
    v.VaultCryptoError,
  );
});

test("the mobile app's copy of the vault core is identical", () => {
  const web = readFileSync(new URL("../src/lib/vault/core.ts", import.meta.url), "utf8");
  const mobileUrl = new URL("../../family/lib/vault/core.ts", import.meta.url);
  let mobile;
  try {
    mobile = readFileSync(mobileUrl, "utf8");
  } catch {
    // Running from a copy of the web app alone (e.g. outside the repository).
    return;
  }
  assert.equal(mobile.replace(/\r\n/g, "\n"), web.replace(/\r\n/g, "\n"), "Copy apps/console/src/lib/vault/core.ts to apps/family/lib/vault/core.ts");
});

test("only the person a vault key was sealed to can open the vault", () => {
  const ada = v.createKeyset(s, "a", FAST).keys;
  const kofi = v.createKeyset(s, "k", FAST).keys;
  const id = crypto.randomUUID();
  const { vaultKey, body } = v.createVault(s, ada, id, "Personal");
  const opened = v.openVault(s, ada, body);
  assert.equal(opened.name, "Personal");
  assert.deepEqual(opened.vaultKey, vaultKey);
  assert.throws(() => v.openVault(s, kofi, body), v.VaultCryptoError);
  // The name is bound to this vault id.
  assert.throws(() => v.openVault(s, ada, { ...body, id: crypto.randomUUID() }), v.VaultCryptoError);
});

test("a renamed vault opens with its new name, and the new name is bound to that vault", () => {
  const ada = v.createKeyset(s, "a", FAST).keys;
  const id = crypto.randomUUID();
  const { vaultKey, body } = v.createVault(s, ada, id, "Personal");
  const renamed = { ...body, ...v.renameVault(s, vaultKey, id, "Bank and money") };
  assert.equal(v.openVault(s, ada, renamed).name, "Bank and money");
  assert.ok(!JSON.stringify(renamed).includes("Bank"));
  // A name encrypted for one vault can't be moved onto another.
  const other = v.createVault(s, ada, crypto.randomUUID(), "Work");
  assert.throws(() => v.openVault(s, ada, { ...other.body, name_nonce: renamed.name_nonce, name_ct: renamed.name_ct }), v.VaultCryptoError);
});

test("rotation: the new key opens everything, the old key opens nothing new, values survive", () => {
  const { keys } = v.createKeyset(s, "rotate-pass", { opslimit: 1, memlimit: 8 * 1024 * 1024 });
  const reader = v.newQuietKey(s);
  const vaultId = crypto.randomUUID();
  const made = v.createVault(s, keys, vaultId, "Family bank");
  const secretId = crypto.randomUUID();
  const stored = { id: secretId, ...v.encryptSecret(s, vaultId, made.vaultKey, 1, secretId, { title: "Bank" }, { password: "hunter2" }) };

  const r = v.rotateVault(s, keys, { id: vaultId, name: "Family bank" }, made.vaultKey, 2, [stored],
    [{ account_id: "reader-1", public_key: v.b64(s, reader.publicKey) }]);
  const after = { ...stored, ...r.body.secrets[0], key_version: 2 };

  // The owner's new copy opens, and so does the kept reader's.
  const opened = v.openVault(s, keys, { id: vaultId, sealed_key: r.body.sealed_key, name_nonce: r.body.name_nonce, name_ct: r.body.name_ct });
  assert.equal(opened.name, "Family bank");
  const readerKey = s.crypto_box_seal_open(v.unb64(s, r.body.readers[0].sealed_key), reader.publicKey, reader.privateKey);
  assert.deepEqual(readerKey, opened.vaultKey);
  assert.equal(v.decryptMeta(s, vaultId, opened.vaultKey, after).title, "Bank");
  assert.equal(v.decryptPayload(s, vaultId, opened.vaultKey, after).password, "hunter2");

  // The old key opens nothing in the rotated vault.
  assert.throws(() => v.decryptMeta(s, vaultId, made.vaultKey, after));
  assert.throws(() => v.decryptPayload(s, vaultId, made.vaultKey, after));
  // A secret added after rotation is out of the old key's reach too.
  const laterId = crypto.randomUUID();
  const later = { id: laterId, ...v.encryptSecret(s, vaultId, opened.vaultKey, 2, laterId, { title: "New" }, { password: "x" }) };
  assert.throws(() => v.decryptMeta(s, vaultId, made.vaultKey, later));

  // Missing item keys (withheld, not fetched) refuse rather than half-rotate.
  assert.throws(() => v.rotateVault(s, keys, { id: vaultId, name: "x" }, made.vaultKey, 2, [{ ...stored, item_key_ct: undefined }], []));
});

test("key check codes: stable per key, different between keys, 5 groups of 4 digits", () => {
  const a = v.b64(s, v.newQuietKey(s).publicKey);
  const b = v.b64(s, v.newQuietKey(s).publicKey);
  assert.match(v.keyCode(s, a), /^\d{4} \d{4} \d{4} \d{4} \d{4}$/);
  assert.equal(v.keyCode(s, a), v.keyCode(s, a));
  assert.notEqual(v.keyCode(s, a), v.keyCode(s, b));
  // A fixed key gives a fixed code on every device (web and phone share this core).
  assert.equal(v.keyCode(s, "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="), v.keyCode(s, "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="));
});

test("succession: a quiet key opens a vault sealed for a successor who has no vault", () => {
  const owner = v.createKeyset(s, "owner passphrase", FAST);
  const made = v.createVault(s, owner.keys, "6f1c0c1e-0000-4000-8000-000000000001", "Family papers");
  const vault = { ...made.body };
  // The successor has only a phone's quiet key; the owner's phone seals to its public half.
  const quiet = v.newQuietKey(s);
  const sealed = v.sealForSuccessor(s, made.vaultKey, v.b64(s, quiet.publicKey));
  assert.equal(v.unb64(s, sealed).length, 32 + 48);
  const opened = v.openInheritedVault(s, quiet, vault, sealed);
  assert.deepEqual(opened.vaultKey, made.vaultKey);
  assert.equal(opened.name, "Family papers");
  // Nobody else's key opens it.
  assert.throws(() => v.openInheritedVault(s, v.newQuietKey(s), vault, sealed), v.VaultCryptoError);
  // A secret the owner saved can be read by the successor with the opened key.
  const secret = v.encryptSecret(s, vault.id, made.vaultKey, 1, "8a1c0c1e-0000-4000-8000-000000000002",
    { title: "Bank" }, { password: "hunter2" });
  const stored = { ...secret, id: "8a1c0c1e-0000-4000-8000-000000000002", key_version: 1 };
  assert.equal(v.decryptPayload(s, vault.id, opened.vaultKey, stored).password, "hunter2");
  // To keep it, they set up a vault and reseal it to their own key.
  const mine = v.createKeyset(s, "successor passphrase", FAST);
  const resealed = v.resealToMe(s, opened.vaultKey, mine.keys);
  assert.equal(v.openVault(s, mine.keys, { ...vault, sealed_key: resealed }).name, "Family papers");
});

test("secrets round-trip, and ciphertexts can't be swapped or altered", () => {
  const keys = v.createKeyset(s, "p", FAST).keys;
  const vaultId = crypto.randomUUID();
  const { vaultKey } = v.createVault(s, keys, vaultId, "V");
  const a = { id: crypto.randomUUID(), ...v.encryptSecret(s, vaultId, vaultKey, 1, "", {}, {}) };
  const id1 = crypto.randomUUID();
  const id2 = crypto.randomUUID();
  const one = { id: id1, ...v.encryptSecret(s, vaultId, vaultKey, 1, id1, { title: "Bank", username: "ada.lovelace" }, { password: "hunter2-Long!" }) };
  const two = { id: id2, ...v.encryptSecret(s, vaultId, vaultKey, 1, id2, { title: "Email" }, { password: "other" }) };
  assert.deepEqual(v.decryptMeta(s, vaultId, vaultKey, one), { title: "Bank", username: "ada.lovelace" });
  assert.deepEqual(v.decryptPayload(s, vaultId, vaultKey, one), { password: "hunter2-Long!" });
  const sent = JSON.stringify(one);
  assert.ok(!sent.includes("hunter2-Long!") && !sent.includes("ada.lovelace") && !sent.includes("title"));
  // Swapping one secret's encrypted title or values into another fails.
  assert.throws(() => v.decryptMeta(s, vaultId, vaultKey, { ...two, meta_nonce: one.meta_nonce, meta_ct: one.meta_ct }), v.VaultCryptoError);
  assert.throws(() => v.decryptPayload(s, vaultId, vaultKey, { ...two, payload_nonce: one.payload_nonce, payload_ct: one.payload_ct }), v.VaultCryptoError);
  // A wrong key version or vault fails.
  assert.throws(() => v.decryptMeta(s, vaultId, vaultKey, { ...one, key_version: 2 }), v.VaultCryptoError);
  assert.throws(() => v.decryptMeta(s, crypto.randomUUID(), vaultKey, one), v.VaultCryptoError);
  // A single flipped bit fails.
  const ct = s.from_base64(one.payload_ct, s.base64_variants.ORIGINAL);
  ct[3] ^= 1;
  const altered = { ...one, payload_ct: s.to_base64(ct, s.base64_variants.ORIGINAL) };
  assert.throws(() => v.decryptPayload(s, vaultId, vaultKey, altered), v.VaultCryptoError);
  // Withheld (high-risk) secrets can't be decrypted until revealed.
  const { item_key_ct, payload_ct, ...withheld } = one;
  assert.throws(() => v.decryptPayload(s, vaultId, vaultKey, withheld), /reveal it first/);
  assert.ok(a && item_key_ct && payload_ct);
});

test("blob sizes match what the server enforces", () => {
  const { keyset } = v.createKeyset(s, "p", FAST);
  const bytes = (t) => s.from_base64(t, s.base64_variants.ORIGINAL).length;
  assert.equal(bytes(keyset.public_key), 32);
  assert.equal(bytes(keyset.kdf.salt), 16);
  assert.equal(bytes(keyset.passphrase_wrap_nonce), 24);
  assert.equal(bytes(keyset.passphrase_wrap), 48);
  const keys = v.createKeyset(s, "p", FAST).keys;
  const vid = crypto.randomUUID();
  const { vaultKey, body } = v.createVault(s, keys, vid, "Personal");
  assert.equal(bytes(body.sealed_key), 80);
  const sec = v.encryptSecret(s, vid, vaultKey, 1, crypto.randomUUID(), { title: "t" }, { password: "p" });
  assert.equal(bytes(sec.item_key_ct), 48);
});

test("generated passwords are the right length and use every chosen set", () => {
  const seen = new Set();
  for (let i = 0; i < 200; i++) {
    const p = v.generatePassword(s, 16);
    assert.equal(p.length, 16);
    assert.ok(/[a-z]/.test(p) && /[A-Z]/.test(p) && /[0-9]/.test(p) && /[^A-Za-z0-9]/.test(p));
    seen.add(p);
  }
  assert.equal(seen.size, 200);
  assert.match(v.generatePassword(s, 12, ["digits"]), /^[2-9]{12}$/);
  assert.throws(() => v.generatePassword(s, 4), v.VaultCryptoError);
});

test("real Argon2id parameters (3 passes, 64 MiB)", () => {
  const start = performance.now();
  const { keyset } = v.createKeyset(s, "correct horse battery staple");
  const setupMs = performance.now() - start;
  assert.equal(keyset.kdf.opslimit, 3);
  assert.equal(keyset.kdf.memlimit, 64 * 1024 * 1024);
  const t = performance.now();
  v.unlockWithPassphrase(s, keyset, "correct horse battery staple");
  console.log(`  Argon2id timings on this machine: setup ${setupMs.toFixed(0)} ms, unlock ${(performance.now() - t).toFixed(0)} ms`);
});

test("vault tags travel in the encrypted label; a vault without tags keeps the bare-name format", () => {
  const ada = v.createKeyset(s, "a", FAST).keys;
  const id = crypto.randomUUID();
  const plain = v.createVault(s, ada, id, "Personal");
  assert.deepEqual(v.openVault(s, ada, plain.body).tags, []);
  // Exactly the old format: the name alone.
  const raw = s.crypto_aead_xchacha20poly1305_ietf_decrypt(null, s.from_base64(plain.body.name_ct, s.base64_variants.ORIGINAL),
    new TextEncoder().encode(`fos-vault|v1|vault-name|${id}`), s.from_base64(plain.body.name_nonce, s.base64_variants.ORIGINAL), plain.vaultKey);
  assert.equal(new TextDecoder().decode(raw), "Personal");

  const tagged = { ...plain.body, ...v.renameVault(s, plain.vaultKey, id, "Bank", [" money ", "Family", "family", ""]) };
  const opened = v.openVault(s, ada, tagged);
  assert.equal(opened.name, "Bank");
  assert.deepEqual(opened.tags, ["money", "Family"], "trimmed, repeats and blanks dropped");
  assert.ok(!JSON.stringify(tagged).includes("money"));

  // A name that only looks like a label stays a name.
  const odd = v.createVault(s, ada, crypto.randomUUID(), '{"v":1,broken');
  assert.equal(v.openVault(s, ada, odd.body).name, '{"v":1,broken');
  assert.equal(v.cleanTags(Array.from({ length: 15 }, (_, i) => `t${i}`)).length, v.MAX_TAGS);
  assert.equal(v.cleanTags(["x".repeat(50)])[0].length, v.MAX_TAG_LENGTH);
});

test("rotating a vault key keeps its tags", () => {
  const ada = v.createKeyset(s, "a", FAST).keys;
  const id = crypto.randomUUID();
  const { vaultKey, body } = v.createVault(s, ada, id, "Work", ["office"]);
  const rotated = v.rotateVault(s, ada, { id, name: "Work", tags: ["office"] }, vaultKey, 2, [], []);
  const opened = v.openVault(s, ada, { id, sealed_key: rotated.body.sealed_key, name_nonce: rotated.body.name_nonce, name_ct: rotated.body.name_ct });
  assert.deepEqual([opened.name, opened.tags], ["Work", ["office"]]);
});

// ---- files (V2) --------------------------------------------------------------------
function encryptWhole(fileKey, fileId, bytes) {
  const pieces = [];
  const n = Math.max(1, Math.ceil(bytes.length / v.FILE_CHUNK));
  for (let i = 0; i < n; i++) pieces.push(v.encryptFileChunk(s, fileKey, fileId, i, i === n - 1, bytes.subarray(i * v.FILE_CHUNK, (i + 1) * v.FILE_CHUNK)));
  return pieces;
}
function decryptWhole(fileKey, fileId, pieces) {
  const parts = pieces.map((p, i) => v.decryptFileChunk(s, fileKey, fileId, i, i === pieces.length - 1, p));
  const out = new Uint8Array(parts.reduce((a, p) => a + p.length, 0));
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
}

test("a file encrypts in pieces and comes back exactly; the size formula matches", () => {
  const ada = v.createKeyset(s, "a", FAST).keys;
  const vid = crypto.randomUUID();
  const { vaultKey } = v.createVault(s, ada, vid, "Docs");
  const fid = crypto.randomUUID();
  const bytes = s.randombytes_buf(v.FILE_CHUNK * 2 + 1234);
  const { fileKey, body } = v.newFile(s, vaultKey, vid, 1, fid, { name: "scan.pdf", mime: "application/pdf", size: bytes.length }, new Uint8Array([1, 2, 3]));
  const pieces = encryptWhole(fileKey, fid, bytes);
  assert.equal(pieces.length, 3);
  assert.equal(pieces.reduce((a, p) => a + p.length, 0), v.encryptedFileSize(bytes.length));
  const key2 = v.openFileKey(s, vaultKey, vid, body);
  assert.deepEqual(decryptWhole(key2, fid, pieces), bytes);
  assert.deepEqual(v.openFileMeta(s, key2, body), { name: "scan.pdf", mime: "application/pdf", size: bytes.length });
  assert.deepEqual([...v.openFileThumb(s, key2, body)], [1, 2, 3]);
  assert.ok(!JSON.stringify(body).includes("scan"), "the name is encrypted");
  // An empty file is one empty piece.
  assert.equal(v.encryptedFileSize(0), v.FILE_CHUNK_OVERHEAD);
  assert.equal(decryptWhole(fileKey, fid, encryptWhole(fileKey, fid, new Uint8Array(0))).length, 0);
});

test("pieces can't be reordered, cut off, or moved to another file", () => {
  const fileKey = s.randombytes_buf(32);
  const fid = crypto.randomUUID();
  const pieces = encryptWhole(fileKey, fid, s.randombytes_buf(v.FILE_CHUNK * 3));
  assert.throws(() => decryptWhole(fileKey, fid, [pieces[1], pieces[0], pieces[2]]), v.VaultCryptoError);
  assert.throws(() => decryptWhole(fileKey, fid, pieces.slice(0, 2)), v.VaultCryptoError, "the end was cut off");
  assert.throws(() => decryptWhole(fileKey, crypto.randomUUID(), pieces), v.VaultCryptoError);
  const flipped = pieces.map((p) => p.slice());
  flipped[1][40] ^= 1;
  assert.throws(() => decryptWhole(fileKey, fid, flipped), v.VaultCryptoError);
  assert.throws(() => v.encryptFileChunk(s, fileKey, fid, 0, false, new Uint8Array(10)), v.VaultCryptoError, "only the last piece may be short");
});

test("rotating a vault key rewraps its file keys; the files themselves don't change", () => {
  const ada = v.createKeyset(s, "a", FAST).keys;
  const vid = crypto.randomUUID();
  const { vaultKey } = v.createVault(s, ada, vid, "Docs");
  const fid = crypto.randomUUID();
  const { fileKey, body } = v.newFile(s, vaultKey, vid, 1, fid, { name: "a.jpg", mime: "image/jpeg", size: 3 });
  const rotated = v.rotateVault(s, ada, { id: vid, name: "Docs" }, vaultKey, 2, [], [], [body]);
  assert.equal(rotated.body.files.length, 1);
  const moved = { ...body, ...rotated.body.files[0], key_version: 2 };
  assert.deepEqual(v.openFileKey(s, rotated.vaultKey, vid, moved), fileKey);
  assert.throws(() => v.openFileKey(s, vaultKey, vid, moved), v.VaultCryptoError, "the old vault key no longer opens it");
});
