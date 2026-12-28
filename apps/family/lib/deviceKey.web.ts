/**
 * This browser's session key (ADR 0007). A P-256 key made by the browser and never extractable: the page can sign with
 * it but can't copy it out, so a copied cookie is useless elsewhere. The phone's version is deviceKey.ts.
 */
const DB = "fos-family-web";
const STORE = "keys";

type Kept = { key: CryptoKey; sessionId: string | null };
let kept: Kept | null = null;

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
  try {
    return await new Promise((resolve, reject) => {
      const req = work(db.transaction(STORE, mode).objectStore(STORE));
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  } finally {
    db.close();
  }
}

export function b64url(bytes: ArrayBuffer | Uint8Array): string {
  let s = "";
  for (const b of new Uint8Array(bytes)) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

const save = (next: Kept) => run("readwrite", (s) => s.put(next, "session"));

/** A fresh key for a sign-in; returns the public key to send with it. */
export async function newSessionKey(): Promise<string> {
  const pair = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, false, ["sign", "verify"]);
  kept = { key: pair.privateKey, sessionId: null };
  // Kept now, not at the end: someone waiting for approval may reload the page meanwhile.
  await save(kept);
  return `p256:${b64url(await crypto.subtle.exportKey("spki", pair.publicKey))}`;
}

/** The sign-in worked: the key belongs to this session from now on. */
export async function bindSessionKey(sessionId: string): Promise<void> {
  await loadSessionKey();
  if (!kept) throw new Error("No key was made for this sign-in.");
  kept = { ...kept, sessionId };
  await save(kept);
}

export async function loadSessionKey(): Promise<void> {
  if (kept) return;
  kept = (await run<Kept | undefined>("readonly", (s) => s.get("session")).catch(() => undefined)) || null;
}

export async function forgetSessionKey(): Promise<void> {
  kept = null;
  await run("readwrite", (s) => s.delete("session")).catch(() => undefined);
}

/** The X-Session-Proof value for one request to `url`, or null without a key. */
export async function signRequest(method: string, url: string): Promise<string | null> {
  await loadSessionKey();
  if (!kept?.sessionId) return null;
  const path = decodeURIComponent(url.replace(/^https?:\/\/[^/]+/, "").split("?")[0]);
  const ts = Math.floor(Date.now() / 1000).toString();
  const nonce = b64url(crypto.getRandomValues(new Uint8Array(18)));
  const data = new TextEncoder().encode(`${method.toUpperCase()}\n${path}\n${ts}\n${nonce}\n${kept.sessionId}`);
  return `${ts}.${nonce}.${b64url(await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, kept.key, data))}`;
}
