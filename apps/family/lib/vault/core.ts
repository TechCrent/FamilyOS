/**
 * D12 vault cryptography, run only on the user's device (ADR 0002 D1).
 *
 * SHARED FILE: an identical copy lives at apps/family/lib/vault/core.ts, and
 * apps/console/tests/vault-crypto.test.mjs fails if the two differ. Edit both.
 *
 * It has no imports: each app passes in its own libsodium (libsodium-wrappers-sumo
 * on the web, react-native-libsodium on phones). Every operation is a direct
 * libsodium construction (design §5.1); nothing here invents cryptography:
 *   - Argon2id (crypto_pwhash) turns the vault passphrase into a key;
 *   - XChaCha20-Poly1305 (AEAD) encrypts keys and data, with associated data
 *     naming what each ciphertext is for and which record it belongs to, so
 *     ciphertexts can't be swapped between records;
 *   - X25519 sealed boxes (crypto_box_seal) give a vault key to a person.
 *
 * Key hierarchy (design §5.2): passphrase / recovery key / device key -> the
 * user's private key -> vault key -> item key -> the secret's values. Titles
 * and other labels are encrypted with the vault key.
 */

export const KDF_OPSLIMIT = 3;
export const KDF_MEMLIMIT = 64 * 1024 * 1024;
const PREFIX = "fos-vault|v1";

/** The libsodium functions the vault uses; both apps' libsodium builds provide them. */
export interface VaultSodium {
  base64_variants: { ORIGINAL: number };
  to_base64(input: Uint8Array, variant: number): string;
  from_base64(input: string, variant: number): Uint8Array;
  randombytes_buf(length: number): Uint8Array;
  randombytes_uniform(upperBound: number): number;
  crypto_pwhash(keyLength: number, password: string, salt: Uint8Array, ops: number, mem: number, alg: number): Uint8Array;
  crypto_pwhash_SALTBYTES: number;
  crypto_pwhash_ALG_ARGON2ID13: number;
  crypto_box_keypair(): { publicKey: Uint8Array; privateKey: Uint8Array };
  crypto_box_seal(message: Uint8Array, publicKey: Uint8Array): Uint8Array;
  crypto_box_seal_open(ciphertext: Uint8Array, publicKey: Uint8Array, privateKey: Uint8Array): Uint8Array;
  crypto_generichash(hashLength: number, message: string | Uint8Array, key: Uint8Array | null): Uint8Array;
  crypto_aead_xchacha20poly1305_ietf_KEYBYTES: number;
  crypto_aead_xchacha20poly1305_ietf_NPUBBYTES: number;
  crypto_aead_xchacha20poly1305_ietf_encrypt(
    message: Uint8Array,
    additionalData: string,
    secretNonce: null,
    publicNonce: Uint8Array,
    key: Uint8Array,
  ): Uint8Array;
  crypto_aead_xchacha20poly1305_ietf_decrypt(
    secretNonce: null,
    ciphertext: Uint8Array,
    additionalData: string,
    publicNonce: Uint8Array,
    key: Uint8Array,
  ): Uint8Array;
  memzero?: (bytes: Uint8Array) => void;
}

export type Keyset = {
  public_key: string;
  kdf: { alg: "argon2id13"; salt: string; opslimit: number; memlimit: number };
  passphrase_wrap_nonce: string;
  passphrase_wrap: string;
  recovery_wrap_nonce: string;
  recovery_wrap: string;
};
export type DeviceWrap = { nonce: string; wrapped: string };
export type KeyPair = { publicKey: Uint8Array; privateKey: Uint8Array };
/**
 * What a member sees in the list, encrypted with the vault key. `type` picks the item's form
 * (login, card, ...); items saved before types existed have none and are read by their category.
 * `hint` is a safe reminder such as a username or a card's last 4 digits.
 */
export type SecretMeta = { title: string; type?: string; username?: string; url?: string; hint?: string; tags?: string[] };
export type SecretPayload = { password?: string; notes?: string; [field: string]: string | undefined };
export type StoredSecret = {
  id: string;
  key_version: number;
  meta_nonce: string;
  meta_ct: string;
  item_key_nonce?: string;
  item_key_ct?: string;
  payload_nonce?: string;
  payload_ct?: string;
};

export class VaultCryptoError extends Error {}

// ---- encoding ---------------------------------------------------------------------

export function b64(s: VaultSodium, bytes: Uint8Array): string {
  return s.to_base64(bytes, s.base64_variants.ORIGINAL);
}
export function unb64(s: VaultSodium, text: string): Uint8Array {
  return s.from_base64(text, s.base64_variants.ORIGINAL);
}
const utf8 = new TextEncoder();
const fromUtf8 = new TextDecoder();

function seal(s: VaultSodium, key: Uint8Array, plaintext: Uint8Array, aad: string) {
  const nonce = s.randombytes_buf(s.crypto_aead_xchacha20poly1305_ietf_NPUBBYTES);
  const ct = s.crypto_aead_xchacha20poly1305_ietf_encrypt(plaintext, aad, null, nonce, key);
  return { nonce: b64(s, nonce), ct: b64(s, ct) };
}

function open(s: VaultSodium, key: Uint8Array, nonce: string, ct: string, aad: string): Uint8Array {
  try {
    return s.crypto_aead_xchacha20poly1305_ietf_decrypt(null, unb64(s, ct), aad, unb64(s, nonce), key);
  } catch {
    throw new VaultCryptoError("Could not decrypt: wrong key, or the data was changed.");
  }
}

/** Overwrite key material that is no longer needed (best effort in JavaScript). */
export function wipe(s: VaultSodium, ...keys: (Uint8Array | null | undefined)[]) {
  for (const k of keys) {
    if (!k) continue;
    if (s.memzero) s.memzero(k);
    else k.fill(0);
  }
}

const aad = {
  passphraseWrap: (publicKey: string) => `${PREFIX}|passphrase-wrap|${publicKey}`,
  recoveryWrap: (publicKey: string) => `${PREFIX}|recovery-wrap|${publicKey}`,
  deviceWrap: (publicKey: string) => `${PREFIX}|device-wrap|${publicKey}`,
  vaultName: (vaultId: string) => `${PREFIX}|vault-name|${vaultId}`,
  meta: (vaultId: string, secretId: string, v: number) => `${PREFIX}|meta|${vaultId}|${secretId}|${v}`,
  itemKey: (vaultId: string, secretId: string, v: number) => `${PREFIX}|item-key|${vaultId}|${secretId}|${v}`,
  payload: (secretId: string) => `${PREFIX}|payload|${secretId}`,
  fileKey: (vaultId: string, fileId: string, v: number) => `${PREFIX}|file-key|${vaultId}|${fileId}|${v}`,
  fileMeta: (fileId: string) => `${PREFIX}|file-meta|${fileId}`,
  fileThumb: (fileId: string) => `${PREFIX}|file-thumb|${fileId}`,
  // Each piece is bound to its file, its place, and whether it's the last (so none can be moved or cut off).
  fileChunk: (fileId: string, index: number, last: boolean) => `${PREFIX}|file-chunk|${fileId}|${index}|${last ? 1 : 0}`,
};

// ---- recovery key display (base32, groups of four) ------------------------------

const B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";

export function formatRecoveryKey(bytes: Uint8Array): string {
  let bits = 0;
  let value = 0;
  let out = "";
  for (const byte of bytes) {
    value = (value << 8) | byte;
    bits += 8;
    while (bits >= 5) {
      out += B32[(value >>> (bits - 5)) & 31];
      bits -= 5;
    }
  }
  if (bits > 0) out += B32[(value << (5 - bits)) & 31];
  return out.match(/.{1,4}/g)!.join("-");
}

export function parseRecoveryKey(text: string): Uint8Array {
  const clean = text.toUpperCase().replace(/[^A-Z2-7]/g, "");
  if (clean.length !== 52) throw new VaultCryptoError("A recovery key has 52 letters and digits.");
  const out: number[] = [];
  let bits = 0;
  let value = 0;
  for (const ch of clean) {
    value = (value << 5) | B32.indexOf(ch);
    bits += 5;
    if (bits >= 8) {
      out.push((value >>> (bits - 8)) & 255);
      bits -= 8;
    }
  }
  return new Uint8Array(out.slice(0, 32));
}

// ---- key set ----------------------------------------------------------------------

function passphraseKey(s: VaultSodium, passphrase: string, kdf: Keyset["kdf"]): Uint8Array {
  if (kdf.alg !== "argon2id13") throw new VaultCryptoError("Unsupported key derivation.");
  return s.crypto_pwhash(
    s.crypto_aead_xchacha20poly1305_ietf_KEYBYTES,
    passphrase,
    unb64(s, kdf.salt),
    kdf.opslimit,
    kdf.memlimit,
    s.crypto_pwhash_ALG_ARGON2ID13,
  );
}

export function newPassphraseWrap(
  s: VaultSodium,
  passphrase: string,
  keys: KeyPair,
  limits = { opslimit: KDF_OPSLIMIT, memlimit: KDF_MEMLIMIT },
): Pick<Keyset, "kdf" | "passphrase_wrap_nonce" | "passphrase_wrap"> {
  const kdf: Keyset["kdf"] = {
    alg: "argon2id13",
    salt: b64(s, s.randombytes_buf(s.crypto_pwhash_SALTBYTES)),
    ...limits,
  };
  const key = passphraseKey(s, passphrase, kdf);
  const wrap = seal(s, key, keys.privateKey, aad.passphraseWrap(b64(s, keys.publicKey)));
  wipe(s, key);
  return { kdf, passphrase_wrap_nonce: wrap.nonce, passphrase_wrap: wrap.ct };
}

/** First-time setup: a key pair, wrapped by the passphrase and by a fresh
 *  recovery key. Only the wrapped forms leave the device. */
export function createKeyset(
  s: VaultSodium,
  passphrase: string,
  limits = { opslimit: KDF_OPSLIMIT, memlimit: KDF_MEMLIMIT },
): { keyset: Keyset; keys: KeyPair; recoveryKey: string } {
  const pair = s.crypto_box_keypair();
  const keys = { publicKey: pair.publicKey, privateKey: pair.privateKey };
  const publicKey = b64(s, keys.publicKey);
  const recovery = newRecoveryWrap(s, keys);
  const keyset: Keyset = {
    public_key: publicKey,
    ...newPassphraseWrap(s, passphrase, keys, limits),
    ...recovery.body,
  };
  return { keyset, keys, recoveryKey: recovery.recoveryKey };
}

/** A new recovery kit for an existing key pair (the old kit stops working). */
export function newRecoveryWrap(
  s: VaultSodium,
  keys: KeyPair,
): { body: Pick<Keyset, "recovery_wrap_nonce" | "recovery_wrap">; recoveryKey: string } {
  const recovery = s.randombytes_buf(32);
  const wrap = seal(s, recovery, keys.privateKey, aad.recoveryWrap(b64(s, keys.publicKey)));
  const recoveryKey = formatRecoveryKey(recovery);
  wipe(s, recovery);
  return { body: { recovery_wrap_nonce: wrap.nonce, recovery_wrap: wrap.ct }, recoveryKey };
}

export function unlockWithPassphrase(s: VaultSodium, keyset: Keyset, passphrase: string): KeyPair {
  const key = passphraseKey(s, passphrase, keyset.kdf);
  try {
    const privateKey = open(s, key, keyset.passphrase_wrap_nonce, keyset.passphrase_wrap, aad.passphraseWrap(keyset.public_key));
    return { publicKey: unb64(s, keyset.public_key), privateKey };
  } catch {
    throw new VaultCryptoError("That passphrase is not right.");
  } finally {
    wipe(s, key);
  }
}

export function unlockWithRecoveryKey(s: VaultSodium, keyset: Keyset, recoveryKey: string): KeyPair {
  const key = parseRecoveryKey(recoveryKey);
  try {
    const privateKey = open(s, key, keyset.recovery_wrap_nonce, keyset.recovery_wrap, aad.recoveryWrap(keyset.public_key));
    return { publicKey: unb64(s, keyset.public_key), privateKey };
  } catch {
    throw new VaultCryptoError("That recovery key is not right.");
  } finally {
    wipe(s, key);
  }
}

// ---- device key (biometric unlock; design §5.4) --------------------------------

/** A random key to keep in this device's secure storage behind biometrics. */
export function newDeviceKey(s: VaultSodium): Uint8Array {
  return s.randombytes_buf(s.crypto_aead_xchacha20poly1305_ietf_KEYBYTES);
}

export function newDeviceWrap(s: VaultSodium, keys: KeyPair, deviceKey: Uint8Array): DeviceWrap {
  const wrap = seal(s, deviceKey, keys.privateKey, aad.deviceWrap(b64(s, keys.publicKey)));
  return { nonce: wrap.nonce, wrapped: wrap.ct };
}

export function unlockWithDeviceKey(s: VaultSodium, keyset: Keyset, wrap: DeviceWrap, deviceKey: Uint8Array): KeyPair {
  try {
    const privateKey = open(s, deviceKey, wrap.nonce, wrap.wrapped, aad.deviceWrap(keyset.public_key));
    return { publicKey: unb64(s, keyset.public_key), privateKey };
  } catch {
    throw new VaultCryptoError("This device's unlock key no longer works. Unlock with your passphrase.");
  }
}

// ---- vaults -----------------------------------------------------------------------

export const MAX_TAGS = 10;
export const MAX_TAG_LENGTH = 30;

/** Trimmed, without repeats (ignoring case), at most MAX_TAGS of at most MAX_TAG_LENGTH characters. */
export function cleanTags(tags: readonly string[]): string[] {
  const out: string[] = [];
  for (const raw of tags) {
    const tag = raw.trim().replace(/\s+/g, " ").slice(0, MAX_TAG_LENGTH);
    if (tag && !out.some((t) => t.toLowerCase() === tag.toLowerCase())) out.push(tag);
    if (out.length === MAX_TAGS) break;
  }
  return out;
}

/**
 * A vault's label: its name, plus its tags when it has any. A vault without tags keeps the
 * original format (the bare name), so vaults made before tags existed read as before.
 */
function encodeLabel(name: string, tags: readonly string[] = []): Uint8Array {
  const clean = cleanTags(tags);
  return utf8.encode(clean.length ? JSON.stringify({ v: 1, name, tags: clean }) : name);
}

function decodeLabel(bytes: Uint8Array): { name: string; tags: string[] } {
  const text = fromUtf8.decode(bytes);
  if (text.startsWith('{"v":1,')) {
    try {
      const label = JSON.parse(text);
      if (typeof label.name === "string" && Array.isArray(label.tags)) {
        return { name: label.name, tags: cleanTags(label.tags.filter((t: unknown) => typeof t === "string")) };
      }
    } catch {
      /* a name that merely looks like JSON */
    }
  }
  return { name: text, tags: [] };
}

export function createVault(s: VaultSodium, keys: KeyPair, vaultId: string, name: string, tags: readonly string[] = []) {
  const vaultKey = s.randombytes_buf(s.crypto_aead_xchacha20poly1305_ietf_KEYBYTES);
  const sealedKey = s.crypto_box_seal(vaultKey, keys.publicKey);
  const encName = seal(s, vaultKey, encodeLabel(name, tags), aad.vaultName(vaultId));
  return {
    vaultKey,
    body: { id: vaultId, name_nonce: encName.nonce, name_ct: encName.ct, sealed_key: b64(s, sealedKey) },
  };
}

export function openVault(
  s: VaultSodium,
  keys: KeyPair,
  vault: { id: string; sealed_key: string; name_nonce: string; name_ct: string },
): { vaultKey: Uint8Array; name: string; tags: string[] } {
  let vaultKey: Uint8Array;
  try {
    vaultKey = s.crypto_box_seal_open(unb64(s, vault.sealed_key), keys.publicKey, keys.privateKey);
  } catch {
    throw new VaultCryptoError("This vault's key is not addressed to you.");
  }
  const { name, tags } = decodeLabel(open(s, vaultKey, vault.name_nonce, vault.name_ct, aad.vaultName(vault.id)));
  return { vaultKey, name, tags };
}

/** A vault's new name and tags, encrypted with its key on the owner's device (the server never sees them). */
export function renameVault(s: VaultSodium, vaultKey: Uint8Array, vaultId: string, name: string, tags: readonly string[] = []) {
  const enc = seal(s, vaultKey, encodeLabel(name, tags), aad.vaultName(vaultId));
  return { name_nonce: enc.nonce, name_ct: enc.ct };
}

// ---- succession ------------------------------------

/**
 * A phone's quiet key (§3a): an X25519 key pair made silently at sign-in. The private
 * half stays in the phone's secure storage; the public half goes to the server, so an
 * owner can seal a vault to a successor who hasn't been told and has no vault.
 */
export function newQuietKey(s: VaultSodium): KeyPair {
  return s.crypto_box_keypair();
}

/**
 * A key's check code (vault review H1): 20 digits in five groups, computed on the phone from
 * the public key itself, never taken from the server. Two people compare codes to know the
 * owner's phone is sealing to the successor's real key and not one the server slipped in.
 * BLAKE2b (crypto_generichash) over a labelled copy of the key; 5 x 13 bits from its output.
 */
export function keyCode(s: VaultSodium, publicKey: string): string {
  const digest = s.crypto_generichash(16, utf8.encode(`${PREFIX}|key-code|${publicKey}`), null);
  const groups: string[] = [];
  for (let i = 0; i < 5; i++) {
    const n = ((digest[i * 3] << 16) | (digest[i * 3 + 1] << 8) | digest[i * 3 + 2]) % 10000;
    groups.push(String(n).padStart(4, "0"));
  }
  return groups.join(" ");
}

/** On the owner's phone: seal an open vault's key to one of a successor's public keys. */
export function sealForSuccessor(s: VaultSodium, vaultKey: Uint8Array, successorPublicKey: string): string {
  return b64(s, s.crypto_box_seal(vaultKey, unb64(s, successorPublicKey)));
}

/**
 * On the successor's phone: open a released package with the key it was sealed to (a quiet
 * key or their vault key). Returns the vault key and the name the owner gave the vault.
 */
export function openInheritedVault(
  s: VaultSodium,
  keys: KeyPair,
  vault: { id: string; name_nonce: string; name_ct: string },
  sealedKey: string,
): { vaultKey: Uint8Array; name: string; tags: string[] } {
  return openVault(s, keys, { ...vault, sealed_key: sealedKey });
}

/** On the successor's phone: reseal an inherited vault's key to their own vault key, to keep it. */
export function resealToMe(s: VaultSodium, vaultKey: Uint8Array, keys: KeyPair): string {
  return b64(s, s.crypto_box_seal(vaultKey, keys.publicKey));
}

// ---- secrets ----------------------------------------------------------------------

export function encryptSecret(
  s: VaultSodium,
  vaultId: string,
  vaultKey: Uint8Array,
  keyVersion: number,
  secretId: string,
  meta: SecretMeta,
  payload: SecretPayload,
) {
  const itemKey = s.randombytes_buf(s.crypto_aead_xchacha20poly1305_ietf_KEYBYTES);
  const m = seal(s, vaultKey, utf8.encode(JSON.stringify(meta)), aad.meta(vaultId, secretId, keyVersion));
  const k = seal(s, vaultKey, itemKey, aad.itemKey(vaultId, secretId, keyVersion));
  const p = seal(s, itemKey, utf8.encode(JSON.stringify(payload)), aad.payload(secretId));
  wipe(s, itemKey);
  return {
    key_version: keyVersion,
    meta_nonce: m.nonce,
    meta_ct: m.ct,
    item_key_nonce: k.nonce,
    item_key_ct: k.ct,
    payload_nonce: p.nonce,
    payload_ct: p.ct,
  };
}

export function decryptMeta(s: VaultSodium, vaultId: string, vaultKey: Uint8Array, secret: StoredSecret): SecretMeta {
  const bytes = open(s, vaultKey, secret.meta_nonce, secret.meta_ct, aad.meta(vaultId, secret.id, secret.key_version));
  return JSON.parse(fromUtf8.decode(bytes)) as SecretMeta;
}

export function decryptPayload(s: VaultSodium, vaultId: string, vaultKey: Uint8Array, secret: StoredSecret): SecretPayload {
  if (!secret.item_key_ct || !secret.item_key_nonce || !secret.payload_ct || !secret.payload_nonce) {
    throw new VaultCryptoError("This secret's values were not sent; reveal it first.");
  }
  const itemKey = open(s, vaultKey, secret.item_key_nonce, secret.item_key_ct, aad.itemKey(vaultId, secret.id, secret.key_version));
  try {
    const bytes = open(s, itemKey, secret.payload_nonce, secret.payload_ct, aad.payload(secret.id));
    return JSON.parse(fromUtf8.decode(bytes)) as SecretPayload;
  } finally {
    wipe(s, itemKey);
  }
}

/**
 * Rotate a vault's key (vault review M1, design §5.3), on the owner's phone.
 *
 * A new vault key replaces the old one. Every secret's labels and item-key wrap are
 * re-encrypted under the new key and key version; the values themselves stay encrypted with
 * their own item keys and don't change. The new key is sealed to the owner and to each
 * read-only holder the owner keeps. Anyone who held only the old key can't read anything
 * added or changed from now on. `secrets` must include every secret with its item key
 * (withheld ones too, fetched after a step-up).
 */
export function rotateVault(
  s: VaultSodium,
  keys: KeyPair,
  vault: { id: string; name: string; tags?: readonly string[] },
  oldVaultKey: Uint8Array,
  newVersion: number,
  secrets: StoredSecret[],
  readers: { account_id: string; public_key: string }[],
  files: StoredFile[] = [],
) {
  const vaultKey = s.randombytes_buf(s.crypto_aead_xchacha20poly1305_ietf_KEYBYTES);
  const encName = seal(s, vaultKey, encodeLabel(vault.name, vault.tags), aad.vaultName(vault.id));
  const out = secrets.map((x) => {
    if (!x.item_key_ct || !x.item_key_nonce) throw new VaultCryptoError("Every secret's key is needed to change the vault key.");
    const meta = open(s, oldVaultKey, x.meta_nonce, x.meta_ct, aad.meta(vault.id, x.id, x.key_version));
    const itemKey = open(s, oldVaultKey, x.item_key_nonce, x.item_key_ct, aad.itemKey(vault.id, x.id, x.key_version));
    const m = seal(s, vaultKey, meta, aad.meta(vault.id, x.id, newVersion));
    const k = seal(s, vaultKey, itemKey, aad.itemKey(vault.id, x.id, newVersion));
    wipe(s, itemKey);
    return { id: x.id, meta_nonce: m.nonce, meta_ct: m.ct, item_key_nonce: k.nonce, item_key_ct: k.ct };
  });
  // A file's own key doesn't change; only its wrap moves to the new vault key.
  const fileWraps = files.map((f) => {
    const fileKey = open(s, oldVaultKey, f.key_nonce, f.key_ct, aad.fileKey(vault.id, f.id, f.key_version));
    const k = seal(s, vaultKey, fileKey, aad.fileKey(vault.id, f.id, newVersion));
    wipe(s, fileKey);
    return { id: f.id, key_nonce: k.nonce, key_ct: k.ct };
  });
  return {
    vaultKey,
    body: {
      files: fileWraps,
      key_version: newVersion,
      name_nonce: encName.nonce,
      name_ct: encName.ct,
      sealed_key: b64(s, s.crypto_box_seal(vaultKey, keys.publicKey)),
      readers: readers.map((r) => ({ account_id: r.account_id, sealed_key: sealForSuccessor(s, vaultKey, r.public_key) })),
      secrets: out,
    },
  };
}

// ---- files and pictures ---------------------

/**
 * A file is encrypted in pieces of FILE_CHUNK bytes, each sealed on its own (nonce, then
 * ciphertext and tag), so a 50 MB file never has to be in memory at once. The file has its own
 * key, wrapped with the vault key; its name and type are encrypted with the file key.
 */
export const FILE_CHUNK = 256 * 1024;
export const FILE_CHUNK_OVERHEAD = 24 + 16;
export type FileMeta = { name: string; mime: string; size: number };
export type StoredFile = {
  id: string;
  key_version: number;
  key_nonce: string;
  key_ct: string;
  meta_nonce: string;
  meta_ct: string;
  thumb_nonce?: string | null;
  thumb_ct?: string | null;
};

/** The encrypted size of a file of `size` bytes. */
export function encryptedFileSize(size: number): number {
  const pieces = Math.max(1, Math.ceil(size / FILE_CHUNK));
  return size + pieces * FILE_CHUNK_OVERHEAD;
}

/** A new file's key, and what the server keeps besides the encrypted pieces. */
export function newFile(
  s: VaultSodium,
  vaultKey: Uint8Array,
  vaultId: string,
  keyVersion: number,
  fileId: string,
  meta: FileMeta,
  thumbnail?: Uint8Array | null,
) {
  const fileKey = s.randombytes_buf(s.crypto_aead_xchacha20poly1305_ietf_KEYBYTES);
  const k = seal(s, vaultKey, fileKey, aad.fileKey(vaultId, fileId, keyVersion));
  const m = seal(s, fileKey, utf8.encode(JSON.stringify(meta)), aad.fileMeta(fileId));
  const t = thumbnail ? seal(s, fileKey, thumbnail, aad.fileThumb(fileId)) : null;
  return {
    fileKey,
    body: {
      id: fileId,
      key_version: keyVersion,
      key_nonce: k.nonce,
      key_ct: k.ct,
      meta_nonce: m.nonce,
      meta_ct: m.ct,
      ...(t ? { thumb_nonce: t.nonce, thumb_ct: t.ct } : {}),
    },
  };
}

export function openFileKey(s: VaultSodium, vaultKey: Uint8Array, vaultId: string, file: StoredFile): Uint8Array {
  return open(s, vaultKey, file.key_nonce, file.key_ct, aad.fileKey(vaultId, file.id, file.key_version));
}

export function openFileMeta(s: VaultSodium, fileKey: Uint8Array, file: StoredFile): FileMeta {
  return JSON.parse(fromUtf8.decode(open(s, fileKey, file.meta_nonce, file.meta_ct, aad.fileMeta(file.id)))) as FileMeta;
}

export function openFileThumb(s: VaultSodium, fileKey: Uint8Array, file: StoredFile): Uint8Array | null {
  return file.thumb_nonce && file.thumb_ct ? open(s, fileKey, file.thumb_nonce, file.thumb_ct, aad.fileThumb(file.id)) : null;
}

/** One piece: its nonce followed by its ciphertext. */
export function encryptFileChunk(s: VaultSodium, fileKey: Uint8Array, fileId: string, index: number, last: boolean, plain: Uint8Array): Uint8Array {
  if (plain.length > FILE_CHUNK || (!last && plain.length !== FILE_CHUNK)) throw new VaultCryptoError("A file piece has the wrong size.");
  const nonce = s.randombytes_buf(s.crypto_aead_xchacha20poly1305_ietf_NPUBBYTES);
  const ct = s.crypto_aead_xchacha20poly1305_ietf_encrypt(plain, aad.fileChunk(fileId, index, last), null, nonce, fileKey);
  const out = new Uint8Array(nonce.length + ct.length);
  out.set(nonce);
  out.set(ct, nonce.length);
  return out;
}

export function decryptFileChunk(s: VaultSodium, fileKey: Uint8Array, fileId: string, index: number, last: boolean, piece: Uint8Array): Uint8Array {
  const n = s.crypto_aead_xchacha20poly1305_ietf_NPUBBYTES;
  if (piece.length < FILE_CHUNK_OVERHEAD) throw new VaultCryptoError("This file is damaged or incomplete.");
  try {
    return s.crypto_aead_xchacha20poly1305_ietf_decrypt(null, piece.subarray(n), aad.fileChunk(fileId, index, last), piece.subarray(0, n), fileKey);
  } catch {
    throw new VaultCryptoError("This file is damaged or incomplete.");
  }
}

// ---- passwords (D12 §10.1) --------------------------------------------------------

const SETS = {
  lower: "abcdefghijkmnopqrstuvwxyz",
  upper: "ABCDEFGHJKLMNPQRSTUVWXYZ",
  digits: "23456789",
  symbols: "!@#$%^&*-_=+?",
};

/** Uniformly random, from the operating system's secure random source, with
 *  at least one character from each chosen set. */
export function generatePassword(
  s: VaultSodium,
  length = 20,
  use: (keyof typeof SETS)[] = ["lower", "upper", "digits", "symbols"],
): string {
  if (length < 8 || length > 128) throw new VaultCryptoError("Choose 8 to 128 characters.");
  const sets = use.map((k) => SETS[k]);
  const all = sets.join("");
  for (;;) {
    let out = "";
    for (let i = 0; i < length; i++) out += all[s.randombytes_uniform(all.length)];
    if (sets.every((set) => [...out].some((ch) => set.includes(ch)))) return out;
  }
}
