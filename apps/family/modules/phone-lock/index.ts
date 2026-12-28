import { Platform } from "react-native";
import { requireOptionalNativeModule } from "expo-modules-core";

/**
 * The phone's own lock as a way in. A key per person in the phone's secure hardware that only works after the
 * lock (fingerprint, face, PIN, pattern or password) is passed, for every use. Android only; elsewhere nothing is offered.
 */
export type KeyMade = { publicKey: string; protection: "strongbox" | "hardware" };

type Native = {
  canUseLock(): boolean;
  hasKey(alias: string): boolean;
  createKey(alias: string): Promise<KeyMade>;
  deleteKey(alias: string): Promise<void>;
  /** Shows the phone's prompt, then signs. Base64url DER. */
  sign(alias: string, message: string, title: string, details: string): Promise<string>;
};

const native = Platform.OS === "android" ? requireOptionalNativeModule<Native>("PhoneLock") : null;

export const PhoneLock = native;
export const phoneLockSupported = () => Boolean(native);
