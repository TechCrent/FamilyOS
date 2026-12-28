/**
 * Signing in and unlocking with the phone's own lock. The key lives in the phone's secure hardware and only
 * works after its lock is passed, for every use; the server keeps the public half. This file holds the phone's side: what
 * is saved, the key, and the calls. What gets saved here is never a password and never a "the lock was passed" flag: only
 * the server, checking a signature, opens an account.
 */
import * as SecureStore from "expo-secure-store";
import { apiFetch } from "./api";
import { getDeviceId, deviceLabel } from "./device";
import { bindSessionKey, newSessionKey } from "./deviceKey";
import { Platform } from "react-native";
import { PhoneLock } from "@/modules/phone-lock";
import { aliasFor, parseEntries, promptWords, withEntry, withoutEntry, type LockEntry } from "./phoneLockLogic";

/** Which app on the phone this is: the server keeps a lock per app. */
export const LOCK_APP = "outsider" as const;
const ENTRIES = "fos.phoneLock.v1";
const OFFERED = "fos.phoneLock.offered.v1";

/** A phone with a lock to use, in this version of Android. A phone without one is never offered it. */
export function lockSupported(): boolean {
  try {
    return Boolean(PhoneLock?.canUseLock());
  } catch {
    return false;
  }
}

export async function savedLocks(): Promise<LockEntry[]> {
  return parseEntries(await SecureStore.getItemAsync(ENTRIES).catch(() => null));
}

async function saveLocks(list: LockEntry[]) {
  await SecureStore.setItemAsync(ENTRIES, JSON.stringify(list));
}

/** Drops this phone's copy (key and note). The server's own end of it is separate. */
export async function forgetLock(username: string) {
  await PhoneLock?.deleteKey(aliasFor(username)).catch(() => undefined);
  await saveLocks(withoutEntry(await savedLocks(), username)).catch(() => undefined);
}

export async function wasOffered(username: string): Promise<boolean> {
  const raw = await SecureStore.getItemAsync(OFFERED).catch(() => null);
  try {
    return (JSON.parse(raw || "[]") as string[]).includes(username.toLowerCase());
  } catch {
    return false;
  }
}

export async function markOffered(username: string) {
  const raw = await SecureStore.getItemAsync(OFFERED).catch(() => null);
  let list: string[] = [];
  try { list = JSON.parse(raw || "[]"); } catch { /* start again */ }
  if (!list.includes(username.toLowerCase())) await SecureStore.setItemAsync(OFFERED, JSON.stringify([...list, username.toLowerCase()]));
}

/** What the server hands the phone to sign: a one-time challenge, and the exact text to sign. */
type Signed = { challenge_id: string; challenge: string; message: string };
type Call = <T>(path: string, init?: RequestInit) => Promise<T>;

/** Turns it on for the person signed in: a new key, the password (and code), then one signature to prove it works. */
export async function turnOn(call: Call, args: { username: string; password: string; otp?: string }): Promise<LockEntry> {
  if (!PhoneLock) throw new Error("This phone can't do that.");
  const alias = aliasFor(args.username);
  const made = await PhoneLock.createKey(alias);
  try {
    const info = await call<{ display_name?: string }>("/auth/session/");
    const name = info.display_name || args.username;
    const challenge = await call<Signed>("/auth/phone-lock/enrol-challenge/", {
      method: "POST", body: JSON.stringify({ password: args.password, otp_code: args.otp || undefined, public_key: made.publicKey }),
    });
    const words = promptWords("enrol", name);
    const signature = await PhoneLock.sign(alias, challenge.message, words.title, words.details);
    const done = await call<{ lock_id: string }>("/auth/phone-lock/enable/", {
      method: "POST", body: JSON.stringify({ challenge_id: challenge.challenge_id, public_key: made.publicKey, signature, protection: made.protection }),
    });
    const entry: LockEntry = { username: args.username, name, lockId: done.lock_id, alias, protection: made.protection };
    await saveLocks(withEntry(await savedLocks(), entry));
    return entry;
  } catch (error) {
    // Nothing half-made stays on the phone. (A key from an earlier turn-on is replaced anyway.)
    await PhoneLock.deleteKey(alias).catch(() => undefined);
    throw error;
  }
}

/** Turns it off: the server first, then this phone's key. Needs nothing, it only makes the account harder to open. */
export async function turnOff(call: Call, username: string) {
  await call("/auth/phone-lock/", { method: "DELETE" });
  await forgetLock(username);
}

/** The server's word on whether it is on for this phone and person, with this phone's copy brought into line. */
export async function checkState(call: Call, username: string): Promise<{ enabled: boolean; usable: boolean }> {
  const state = await call<{ enabled: boolean; usable: boolean }>("/auth/phone-lock/");
  if (!state.enabled) await forgetLock(username);
  return state;
}

async function sign(entry: LockEntry, purpose: "signin" | "unlock", c: Signed): Promise<string> {
  if (!PhoneLock) throw new Error("This phone can't do that.");
  const words = promptWords(purpose, entry.name);
  return PhoneLock.sign(entry.alias, c.message, words.title, words.details);
}

export type LockLogin = { token: string; session_id: string; family_group_id: string | null; account: { username: string; former_usernames?: string[]; first_time?: boolean; two_step_blocked?: boolean } };

/** Signs in with the lock: asks the server for a challenge, shows the phone's prompt, sends the signature. */
export async function signInWithLock(entry: LockEntry, otp?: string): Promise<LockLogin> {
  const fingerprint = await getDeviceId();
  const challenge = await apiFetch<Signed & { needs_code?: boolean }>("/auth/phone-lock/sign-in-challenge/", {
    method: "POST", body: JSON.stringify({ lock_id: entry.lockId, device_fingerprint: fingerprint }),
  });
  if (challenge.needs_code && !(otp || "").trim()) {
    // The code first, so the phone's prompt is only shown once.
    const error = new Error("Enter the code from your authenticator app, or a recovery code.") as Error & { code?: string };
    error.code = "mfa_required";
    throw error;
  }
  const signature = await sign(entry, "signin", challenge);
  const proofKey = await newSessionKey();
  const login = await apiFetch<LockLogin>("/auth/phone-lock/sign-in/", {
    method: "POST",
    headers: { "X-Device-Platform": Platform.OS },
    body: JSON.stringify({
      challenge_id: challenge.challenge_id, signature, device_fingerprint: fingerprint, device_label: deviceLabel(),
      proof_key: proofKey, surface: LOCK_APP, otp_code: otp || undefined,
    }),
  });
  await bindSessionKey(login.session_id);
  return login;
}

/** Unlocks the session that locked itself after a quiet spell. */
export async function unlockWithLock(call: Call, entry: LockEntry): Promise<void> {
  const challenge = await call<Signed>("/auth/phone-lock/unlock-challenge/", { method: "POST" });
  const signature = await sign(entry, "unlock", challenge);
  await call("/auth/phone-lock/unlock/", { method: "POST", body: JSON.stringify({ challenge_id: challenge.challenge_id, signature }) });
}
