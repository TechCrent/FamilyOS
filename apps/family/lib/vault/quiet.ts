/**
 * This phone's quiet key.
 *
 * Made silently the first time someone signs in on this phone, for everyone, so having one
 * says nothing. The private half stays in the phone's secure storage and never leaves it;
 * the public half is sent to the server. It lets a vault owner seal a vault to a successor
 * who hasn't been told and has no vault. It opens nothing until a vault is released to them.
 */
import * as SecureStore from "expo-secure-store";
import { apiFetch } from "../api";
import * as vc from "./sodium";

const keyName = (username: string) => `fos_vault_quiet_${username.replace(/[^A-Za-z0-9._-]/g, "_")}`;

/** This phone's quiet key pair for this person, or null if it has none. */
export async function getQuietKey(username: string): Promise<vc.KeyPair | null> {
  const stored = await SecureStore.getItemAsync(keyName(username)).catch(() => null);
  if (!stored) return null;
  const s = await vc.loadSodium();
  const { pk, sk } = JSON.parse(stored) as { pk: string; sk: string };
  return { publicKey: vc.unb64(s, pk), privateKey: vc.unb64(s, sk) };
}

/** Make the key if needed and tell the server its public half. Quiet: never throws. */
export async function ensureQuietKey(username: string, token: string, familyGroupId?: string | null): Promise<void> {
  try {
    const s = await vc.loadSodium();
    let keys = await getQuietKey(username);
    if (!keys) {
      keys = vc.newQuietKey(s);
      await SecureStore.setItemAsync(keyName(username), JSON.stringify({ pk: vc.b64(s, keys.publicKey), sk: vc.b64(s, keys.privateKey) }));
    }
    await apiFetch("/vault/quiet-key/", {
      method: "POST",
      token,
      familyGroupId,
      body: JSON.stringify({ public_key: vc.b64(s, keys.publicKey) }),
    });
  } catch {
    // No vault support on this build, or offline: try again at the next sign-in.
  }
}
