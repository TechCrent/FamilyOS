/**
 * What this phone keeps under a username: appearance, the vault's quiet key and key checks (vault/quiet.ts,
 * vault/keychecks.ts). When the username changes, here or on another device, they move to the new one. The quiet key
 * matters most: a vault may already be sealed to it, and a new one couldn't open that vault.
 */
import * as SecureStore from "expo-secure-store";

const KEPT: ((name: string) => string)[] = [
  (name) => `fos.appearance.v1.${name}`,
  (name) => `fos_vault_quiet_${name}`,
  (name) => `fos_vault_keychecks_${name}`,
];
const safe = (username: string) => username.replace(/[^A-Za-z0-9._-]/g, "_");

/** Move everything kept under old usernames to the current one. Never overwrites, and an old copy goes only once the new one is saved. */
export async function moveKept(former: string[] | undefined, current: string): Promise<void> {
  for (const old of [...(former || [])].reverse()) { // newest first
    if (safe(old) === safe(current)) continue;
    for (const key of KEPT) {
      try {
        const value = await SecureStore.getItemAsync(key(safe(old)));
        if (value === null || (await SecureStore.getItemAsync(key(safe(current)))) !== null) continue;
        await SecureStore.setItemAsync(key(safe(current)), value);
        await SecureStore.deleteItemAsync(key(safe(old)));
      } catch {
        // Still under the old name: tried again the next time the server names it.
      }
    }
  }
}
