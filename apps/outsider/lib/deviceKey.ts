/**
 * This phone's session key. An Ed25519 key
 * made at sign-in and kept in the phone's secure storage; only its public half is sent. Every request
 * is signed with it, so a copied token is useless on any other device.
 */
import * as SecureStore from "expo-secure-store";

const STORE = "fos.sessionKey.v1";

type Sodium = typeof import("react-native-libsodium");
let loading: Promise<Sodium> | null = null;
function sodium(): Promise<Sodium> {
  loading ??= (async () => {
    const lib = await import("react-native-libsodium");
    await lib.ready;
    return lib;
  })();
  return loading;
}

let pending: Uint8Array | null = null;
let current: { sessionId: string; secret: Uint8Array } | null = null;

function b64(s: Sodium, bytes: Uint8Array) {
  return s.to_base64(bytes, s.base64_variants.URLSAFE_NO_PADDING);
}

/** A fresh key for a sign-in; returns the public key to send with it. */
export async function newSessionKey(): Promise<string> {
  const s = await sodium();
  const pair = s.crypto_sign_keypair();
  pending = pair.privateKey;
  return `ed25519:${b64(s, pair.publicKey)}`;
}

/** The sign-in worked: keep the key with its session. */
export async function bindSessionKey(sessionId: string) {
  if (!pending) throw new Error("No device key was made for this sign-in.");
  const s = await sodium();
  current = { sessionId, secret: pending };
  pending = null;
  await SecureStore.setItemAsync(STORE, JSON.stringify({ sessionId, secret: b64(s, current.secret) }));
}

/** On launch: the stored key, if any. */
export async function loadSessionKey() {
  if (current) return;
  const raw = await SecureStore.getItemAsync(STORE).catch(() => null);
  if (!raw) return;
  try {
    const s = await sodium();
    const v = JSON.parse(raw) as { sessionId: string; secret: string };
    current = { sessionId: v.sessionId, secret: s.from_base64(v.secret, s.base64_variants.URLSAFE_NO_PADDING) };
  } catch {
    current = null;
  }
}

export async function forgetSessionKey() {
  current = null;
  pending = null;
  await SecureStore.deleteItemAsync(STORE).catch(() => undefined);
}

/** The X-Session-Proof value for one request to `url`, or null without a key. */
export async function signRequest(method: string, url: string): Promise<string | null> {
  if (!current) await loadSessionKey();
  if (!current) return null;
  const s = await sodium();
  const path = decodeURIComponent(url.replace(/^https?:\/\/[^/]+/, "").split("?")[0]);
  const ts = Math.floor(Date.now() / 1000).toString();
  const nonce = b64(s, s.randombytes_buf(18));
  const sig = s.crypto_sign_detached(`${method.toUpperCase()}\n${path}\n${ts}\n${nonce}\n${current.sessionId}`, current.secret);
  return `${ts}.${nonce}.${b64(s, sig)}`;
}
