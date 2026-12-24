// Per-install device identifier, kept in the device keychain so it survives app restarts (as in the
// family app). The server only lets an account sign in from registered devices: the family's
// console approves every phone first. It identifies this install; it never replaces the password.
import * as SecureStore from "expo-secure-store";
import { phoneModel } from "./phoneModel";

const DEVICE_KEY = "fos.circle.deviceId";
const SIGNED_IN_KEY = "fos.circle.installSignedIn";

function randomId(): string {
  // An identifier, not a secret. React Native has no crypto.randomUUID.
  const hex = "0123456789abcdef";
  let out = "";
  for (let i = 0; i < 32; i++) out += hex[Math.floor(Math.random() * 16)];
  return `${out.slice(0, 8)}-${out.slice(8, 12)}-${out.slice(12, 16)}-${out.slice(16, 20)}-${out.slice(20)}`;
}

export async function getDeviceId(): Promise<string> {
  let id = await SecureStore.getItemAsync(DEVICE_KEY);
  if (!id) {
    id = randomId();
    await SecureStore.setItemAsync(DEVICE_KEY, id);
  }
  return id;
}

export async function hasSignedInOnThisInstall(): Promise<boolean> {
  return (await SecureStore.getItemAsync(SIGNED_IN_KEY)) === "1";
}

export async function markInstallSignedIn(): Promise<void> {
  await SecureStore.setItemAsync(SIGNED_IN_KEY, "1");
}

export function deviceLabel(): string {
  return phoneModel().replace("|", " ").trim() || "Phone";
}
