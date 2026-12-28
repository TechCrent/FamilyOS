/**
 * The vault's device key, kept on this phone behind its own lock (fingerprint, face, PIN, pattern or password).
 * Phones that turned this on before 0.60.0 have the key in expo-secure-store, which takes a fingerprint only; that keeps
 * working until they turn on the new one.
 */
import * as SecureStore from "expo-secure-store";
import { VaultLock } from "@/modules/vault-lock";

export type LockKind = "phone" | "fingerprint";

const clean = (username: string) => (username || "user").replace(/[^A-Za-z0-9._-]/g, "_");
const oldName = (username: string) => `fos_vault_device_key_${clean(username)}`;
const boxName = (username: string) => `fos_vault_lock_box_${clean(username)}`;
const alias = (username: string) => `fos_vault_lock_${clean(username)}`;

/** Kept in the box's place once a saved key was forgotten, so its dead button doesn't come back. */
const NONE = "none";

/** The lock this phone can use for the vault, or null. */
export function lockKind(): LockKind | null {
  try {
    if (VaultLock) return VaultLock.canUseLock() ? "phone" : null;
    return SecureStore.canUseBiometricAuthentication() ? "fingerprint" : null;
  } catch {
    return null;
  }
}

/** Which one is already saved here, if any. An old one can't be seen without asking, so it is assumed. */
export async function savedKind(username: string): Promise<LockKind | null> {
  const box = await SecureStore.getItemAsync(boxName(username)).catch(() => null);
  if (box === NONE) return null;
  return box ? "phone" : "fingerprint";
}

/** Coded so lockProblem() can explain it. */
function missing(): Error {
  return Object.assign(new Error("Nothing is saved on this phone."), { code: "ERR_NO_KEY" });
}

export async function readDeviceKey(username: string): Promise<string> {
  const title = "Unlock your vault";
  const box = await SecureStore.getItemAsync(boxName(username));
  if (box) {
    if (!VaultLock || box === NONE) throw missing();
    return VaultLock.open(alias(username), box, title);
  }
  const stored = await SecureStore.getItemAsync(oldName(username), { requireAuthentication: true, authenticationPrompt: title });
  if (!stored) throw missing();
  return stored;
}

export async function saveDeviceKey(username: string, key: string): Promise<void> {
  const title = "Use your phone's lock for the vault";
  if (!VaultLock) {
    await SecureStore.setItemAsync(oldName(username), key, { requireAuthentication: true, authenticationPrompt: title });
    await SecureStore.deleteItemAsync(boxName(username)).catch(() => undefined);
    return;
  }
  const box = await VaultLock.seal(alias(username), key, title);
  await SecureStore.setItemAsync(boxName(username), box);
  await SecureStore.deleteItemAsync(oldName(username)).catch(() => undefined);
}

export async function forgetDeviceKey(username: string): Promise<void> {
  await VaultLock?.deleteKey(alias(username)).catch(() => undefined);
  await SecureStore.setItemAsync(boxName(username), NONE).catch(() => undefined);
  await SecureStore.deleteItemAsync(oldName(username)).catch(() => undefined);
}
