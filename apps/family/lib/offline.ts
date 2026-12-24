/**
 * The last-loaded Home, Tasks and Calendar, kept for when the phone is offline (Batch 13.4).
 *
 * - Only lists screens opt into (tasks, calendar events): never amounts, documents, messages or the vault.
 * - Encrypted on the phone with a key held in its secure storage; the file alone is unreadable.
 * - One file per person, removed with its key on sign-out.
 * - Read-only: nothing can be done offline, the app only shows what it last saw, marked with the time.
 */
import * as FileSystem from "expo-file-system";
import * as SecureStore from "expo-secure-store";

const KEY_STORE = "fos.offlineKey.v1";
const DIR = `${FileSystem.documentDirectory || ""}offline/`;
const MAX_ENTRIES = 12;

type Entry = { at: string; value: unknown };
type Sodium = typeof import("react-native-libsodium");

// The phone build of libsodium has no text helpers, so text goes in and out as UTF-8 bytes here.
function toUtf8(text: string): Uint8Array {
  const out: number[] = [];
  for (const ch of text) {
    const c = ch.codePointAt(0) as number;
    if (c < 0x80) out.push(c);
    else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 63));
    else if (c < 0x10000) out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    else out.push(0xf0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
  }
  return Uint8Array.from(out);
}

function fromUtf8(bytes: Uint8Array): string {
  let out = "";
  for (let i = 0; i < bytes.length; ) {
    const b = bytes[i];
    let c: number;
    if (b < 0x80) { c = b; i += 1; }
    else if (b < 0xe0) { c = ((b & 31) << 6) | (bytes[i + 1] & 63); i += 2; }
    else if (b < 0xf0) { c = ((b & 15) << 12) | ((bytes[i + 1] & 63) << 6) | (bytes[i + 2] & 63); i += 3; }
    else { c = ((b & 7) << 18) | ((bytes[i + 1] & 63) << 12) | ((bytes[i + 2] & 63) << 6) | (bytes[i + 3] & 63); i += 4; }
    out += String.fromCodePoint(c);
  }
  return out;
}

let loading: Promise<Sodium> | null = null;
function sodium(): Promise<Sodium> {
  loading ??= (async () => {
    const lib = await import("react-native-libsodium");
    await lib.ready;
    return lib;
  })();
  return loading;
}

async function key(s: Sodium): Promise<Uint8Array> {
  const saved = await SecureStore.getItemAsync(KEY_STORE);
  if (saved) return s.from_base64(saved, s.base64_variants.ORIGINAL);
  const made = s.randombytes_buf(s.crypto_secretbox_KEYBYTES);
  await SecureStore.setItemAsync(KEY_STORE, s.to_base64(made, s.base64_variants.ORIGINAL));
  return made;
}

async function fileFor(s: Sodium, person: string) {
  // The person's name never appears on disk: the file is named by a hash of it.
  return `${DIR}${s.to_hex(s.crypto_generichash(16, person, null))}.bin`;
}

async function readAll(person: string): Promise<Record<string, Entry>> {
  try {
    const s = await sodium();
    const file = await fileFor(s, person);
    const info = await FileSystem.getInfoAsync(file);
    if (!info.exists) return {};
    const packed = s.from_base64(await FileSystem.readAsStringAsync(file), s.base64_variants.ORIGINAL);
    const nonce = packed.slice(0, s.crypto_secretbox_NONCEBYTES);
    const plain = s.crypto_secretbox_open_easy(packed.slice(s.crypto_secretbox_NONCEBYTES), nonce, await key(s));
    return JSON.parse(fromUtf8(plain)) as Record<string, Entry>;
  } catch {
    return {}; // unreadable or from an old key: start again
  }
}

let writing: Promise<void> = Promise.resolve();

/** Keep the latest answer for `path`. Writes are queued so two screens saving at once can't clash. */
export function saveOffline(person: string, path: string, value: unknown) {
  writing = writing.then(async () => {
    try {
      const s = await sodium();
      const all = await readAll(person);
      all[path] = { at: new Date().toISOString(), value };
      const kept = Object.fromEntries(Object.entries(all).sort((a, b) => b[1].at.localeCompare(a[1].at)).slice(0, MAX_ENTRIES));
      const nonce = s.randombytes_buf(s.crypto_secretbox_NONCEBYTES);
      const box = s.crypto_secretbox_easy(toUtf8(JSON.stringify(kept)), nonce, await key(s));
      const packed = new Uint8Array(nonce.length + box.length);
      packed.set(nonce);
      packed.set(box, nonce.length);
      await FileSystem.makeDirectoryAsync(DIR, { intermediates: true }).catch(() => undefined);
      await FileSystem.writeAsStringAsync(await fileFor(s, person), s.to_base64(packed, s.base64_variants.ORIGINAL));
    } catch {
      // Not being able to keep an offline copy never gets in the way of the app.
    }
  });
}

export async function loadOffline(person: string, path: string): Promise<Entry | null> {
  await writing;
  return (await readAll(person))[path] || null;
}

/** Sign-out: the saved copies and their key go. */
export async function forgetOffline() {
  await writing.catch(() => undefined);
  await FileSystem.deleteAsync(DIR, { idempotent: true }).catch(() => undefined);
  await SecureStore.deleteItemAsync(KEY_STORE).catch(() => undefined);
}
