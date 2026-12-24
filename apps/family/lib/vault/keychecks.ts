/**
 * Key checks (vault security review H1, docs/security/d12-vault-review-2026-11-29.md).
 *
 * The owner's phone seals vaults to keys the server lists for each successor. A server
 * could list a key of its own. So the phone remembers, on the phone only, which key codes
 * the owner has compared with each successor in person ("checked"):
 *
 * - Checked successor, known key: sealed as normal.
 * - Checked successor, a key whose code the owner hasn't compared: held back, and the owner
 *   is asked to check again before anything is sealed to it.
 * - Successor not checked yet: sealed (trust on first use) and shown as "Not checked".
 *
 * Nothing here is sent to the server: the server is what this protects against.
 */
import * as SecureStore from "expo-secure-store";

export type KeyCheck = { checked: boolean; codes: string[] };
type Store = Record<string, KeyCheck>; // successor account id -> check

const name = (username: string) => `fos_vault_keychecks_${username.replace(/[^A-Za-z0-9._-]/g, "_")}`;

export async function loadChecks(username: string): Promise<Store> {
  try {
    const raw = await SecureStore.getItemAsync(name(username));
    return raw ? (JSON.parse(raw) as Store) : {};
  } catch {
    return {};
  }
}

async function save(username: string, store: Store) {
  await SecureStore.setItemAsync(name(username), JSON.stringify(store));
}

/** The owner compared these codes with the successor: trust exactly these. */
export async function markChecked(username: string, successorId: string, codes: string[]) {
  const store = await loadChecks(username);
  store[successorId] = { checked: true, codes: [...new Set(codes)] };
  await save(username, store);
}

export async function clearCheck(username: string, successorId: string) {
  const store = await loadChecks(username);
  delete store[successorId];
  await save(username, store);
}

/** May the phone seal to this key now? Records first-use keys for successors not yet checked. */
export async function maySeal(username: string, successorId: string, code: string, store?: Store): Promise<boolean> {
  const s = store ?? (await loadChecks(username));
  const rec = s[successorId];
  if (rec?.checked) return rec.codes.includes(code);
  s[successorId] = { checked: false, codes: [...new Set([...(rec?.codes || []), code])] };
  if (!store) await save(username, s);
  return true;
}

export async function saveChecks(username: string, store: Store) {
  await save(username, store);
}

export type CheckState = "checked" | "not_checked" | "changed";

export function stateOf(rec: KeyCheck | undefined, codes: string[]): CheckState {
  if (!rec?.checked) return "not_checked";
  return codes.every((c) => rec.codes.includes(c)) ? "checked" : "changed";
}
