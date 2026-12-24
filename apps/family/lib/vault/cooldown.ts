/**
 * A growing wait after wrong unlock attempts (design §5.4; vault review L3). Unlocking happens on the phone,
 * so the phone keeps count, in secure storage so closing the app doesn't reset it. After 5 wrong tries in a
 * row: 30 seconds, doubling with each further miss, up to 15 minutes. A right answer clears it.
 * Covers the passphrase and the recovery kit. Argon2id stays the real protection; this slows a person
 * holding the phone.
 */
import * as SecureStore from "expo-secure-store";

const STORE = "fos.vault.unlockFailures.v1";
const FREE_TRIES = 5;
const FIRST_WAIT = 30;
const LONGEST_WAIT = 15 * 60;

type State = { count: number; until: number };

async function read(): Promise<State> {
  try {
    const raw = await SecureStore.getItemAsync(STORE);
    const v = raw ? (JSON.parse(raw) as State) : null;
    return v && typeof v.count === "number" && typeof v.until === "number" ? v : { count: 0, until: 0 };
  } catch {
    return { count: 0, until: 0 };
  }
}

/** Throws a plain message while a wait is running. Call before trying to unlock. */
export async function checkCooldown(): Promise<void> {
  const left = Math.ceil(((await read()).until - Date.now()) / 1000);
  if (left > 0) {
    const when = left >= 60 ? `${Math.ceil(left / 60)} minutes` : `${left} seconds`;
    throw new Error(`Too many wrong tries. Try again in ${when}.`);
  }
}

export async function unlockFailed(): Promise<void> {
  const state = await read();
  const count = state.count + 1;
  const extra = count - FREE_TRIES;
  const wait = extra >= 0 ? Math.min(FIRST_WAIT * 2 ** extra, LONGEST_WAIT) : 0;
  await SecureStore.setItemAsync(STORE, JSON.stringify({ count, until: wait ? Date.now() + wait * 1000 : 0 })).catch(() => undefined);
}

export async function unlockSucceeded(): Promise<void> {
  await SecureStore.deleteItemAsync(STORE).catch(() => undefined);
}
