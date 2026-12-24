/**
 * This console's device key. A P-256 key
 * made by the browser at sign-in, kept in IndexedDB and never extractable: page scripts can use it to
 * sign but can't copy it out. Every request is signed with it, so a copied cookie is useless elsewhere.
 */
const DB = "fos-device-key";
const STORE = "keys";
const ID = "session";

let cached: CryptoKey | null = null;

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE);
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function run<T>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const req = work(db.transaction(STORE, mode).objectStore(STORE));
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function b64url(bytes: ArrayBuffer): string {
  let s = "";
  for (const b of new Uint8Array(bytes)) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** A fresh key for a new sign-in; returns the public key to send with it. */
export async function newSessionKey(): Promise<string> {
  const pair = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, false, ["sign", "verify"]);
  await run("readwrite", (s) => s.put(pair.privateKey, ID));
  cached = pair.privateKey;
  return `p256:${b64url(await crypto.subtle.exportKey("spki", pair.publicKey))}`;
}

async function privateKey(): Promise<CryptoKey | null> {
  if (cached) return cached;
  cached = (await run<CryptoKey | undefined>("readonly", (s) => s.get(ID)).catch(() => undefined)) || null;
  return cached;
}

/** The X-Session-Proof value for one request, or null without a key. */
export async function signRequest(method: string, path: string, sessionId: string): Promise<string | null> {
  const key = await privateKey();
  if (!key) return null;
  const ts = Math.floor(Date.now() / 1000).toString();
  const nonce = b64url(crypto.getRandomValues(new Uint8Array(18)).buffer);
  const data = new TextEncoder().encode(`${method.toUpperCase()}\n${path}\n${ts}\n${nonce}\n${sessionId}`);
  const sig = await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, key, data);
  return `${ts}.${nonce}.${b64url(sig)}`;
}

export async function forgetSessionKey() {
  cached = null;
  await run("readwrite", (s) => s.delete(ID)).catch(() => undefined);
}
