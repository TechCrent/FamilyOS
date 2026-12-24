// End-to-end: the real web vault crypto against a running backend.
// Run by backend/apps/vault/tests/test_vault_e2e.py; args: <api base> <token> <family id>.
import assert from "node:assert/strict";

import sodium from "libsodium-wrappers-sumo";

import * as v from "../src/lib/vault/core.ts";

const [base, token, family] = process.argv.slice(2);
await sodium.ready;
const s = sodium;
const steps = [];

async function api(path, method = "GET", body) {
  const res = await fetch(`${base}/vault${path}`, {
    method,
    headers: { Authorization: `Bearer ${token}`, "X-Family-Group-Id": family, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await res.text();
  return { status: res.status, json: text ? JSON.parse(text) : null };
}

// 1. Setup with the real Argon2id parameters; the server accepts only ciphertext.
const { keyset, keys, recoveryKey } = v.createKeyset(s, "correct horse battery staple");
assert.equal((await api("/keyset/", "POST", keyset)).status, 201);
assert.equal((await api("/vaults/", "POST", v.createVault(s, keys, crypto.randomUUID(), "x").body)).status, 400);
assert.equal((await api("/keyset/recovery-confirmed/", "POST", {})).status, 200);
const made = v.createVault(s, keys, crypto.randomUUID(), "Personal");
assert.equal((await api("/vaults/", "POST", made.body)).status, 201);
steps.push("setup");

// 2. A fresh unlock from what the server returns.
const served = (await api("/keyset/")).json;
const unlocked = v.unlockWithPassphrase(s, served, "correct horse battery staple");
const [vault] = (await api("/vaults/")).json;
const { vaultKey, name } = v.openVault(s, unlocked, vault);
assert.equal(name, "Personal");
steps.push("unlock");

// 3. Secrets: a normal one and a high-risk one.
const normalId = crypto.randomUUID();
const highId = crypto.randomUUID();
const add = (id, meta, payload, category, risk) =>
  api(`/vaults/${vault.id}/secrets/`, "POST", {
    id, category, risk, ...v.encryptSecret(s, vault.id, vaultKey, vault.key_version, id, meta, payload),
  });
assert.equal((await add(normalId, { title: "Bank", username: "ada" }, { password: "hunter2-Long!" }, "login", "normal")).status, 201);
assert.equal((await add(highId, { title: "Email recovery" }, { notes: "1111-2222" }, "recovery_codes", "high")).status, 201);
const list = (await api(`/vaults/${vault.id}/secrets/`)).json;
const byId = Object.fromEntries(list.map((x) => [x.id, x]));
assert.deepEqual(v.decryptMeta(s, vault.id, vaultKey, byId[normalId]), { title: "Bank", username: "ada" });
assert.equal(v.decryptPayload(s, vault.id, vaultKey, byId[normalId]).password, "hunter2-Long!");
assert.equal(v.decryptMeta(s, vault.id, vaultKey, byId[highId]).title, "Email recovery");
assert.ok(byId[highId].withheld && !byId[highId].payload_ct);
assert.ok(!JSON.stringify(list).includes("hunter2") && !JSON.stringify(list).includes("Bank"));
steps.push("secrets");

// 4. High-risk reveal needs step-up, then decrypts.
assert.equal((await api(`/vaults/${vault.id}/secrets/${highId}/reveal/`, "POST", {})).status, 403);
assert.equal((await api("/step-up/", "POST", { password: process.env.VAULT_E2E_PASSWORD })).status, 200);
const revealed = (await api(`/vaults/${vault.id}/secrets/${highId}/reveal/`, "POST", {})).json;
assert.equal(v.decryptPayload(s, vault.id, vaultKey, revealed).notes, "1111-2222");
steps.push("high-risk reveal");

// 5. Edit with the revision check.
const edited = v.encryptSecret(s, vault.id, vaultKey, vault.key_version, normalId, { title: "Bank" }, { password: "new-Pass-123!" });
assert.equal((await api(`/vaults/${vault.id}/secrets/${normalId}/`, "PUT", { ...edited, category: "login", risk: "normal", revision: 1 })).status, 200);
const after = (await api(`/vaults/${vault.id}/secrets/`)).json.find((x) => x.id === normalId);
assert.equal(v.decryptPayload(s, vault.id, vaultKey, after).password, "new-Pass-123!");
steps.push("edit");

// 6. Forgotten passphrase: the recovery kit opens it, a new passphrase is set (after step-up).
const recovered = v.unlockWithRecoveryKey(s, served, recoveryKey);
assert.deepEqual(recovered.privateKey, keys.privateKey);
const changed = (await api("/keyset/passphrase/", "PUT", v.newPassphraseWrap(s, "a brand new passphrase", recovered))).json;
assert.deepEqual(v.unlockWithPassphrase(s, changed, "a brand new passphrase").privateKey, keys.privateKey);
assert.throws(() => v.unlockWithPassphrase(s, changed, "correct horse battery staple"));
steps.push("recovery");

console.log(JSON.stringify({ ok: true, steps }));
