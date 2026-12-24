// Per-install device identifier (D13 §5), kept in the device keychain via
// expo-secure-store so it survives app restarts. It identifies this install to
// the server; it never replaces the password.
import * as SecureStore from "expo-secure-store";
import { Platform } from "react-native";
import { phoneModel } from "./phoneModel";

const DEVICE_KEY = "fos.deviceId";
const SIGNED_IN_KEY = "fos.installSignedIn";

function randomId(): string {
  // An identifier, not a secret: the server still requires the password (and
  // the authenticator code once set up). React Native has no crypto.randomUUID.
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
  return Platform.OS === "ios" ? "iPhone" : phoneModel().replace("|", " ").trim() || "Android phone";
}
