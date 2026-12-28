import { Platform } from "react-native";
import { requireOptionalNativeModule } from "expo-modules-core";

/** Seals the vault's device key with a hardware key that needs the phone's own lock for every use. Android only. */
type Native = {
  canUseLock(): boolean;
  hasKey(alias: string): boolean;
  deleteKey(alias: string): Promise<void>;
  /** Makes a new key, shows the phone's prompt and returns the sealed text. */
  seal(alias: string, text: string, title: string): Promise<string>;
  open(alias: string, sealed: string, title: string): Promise<string>;
};

export const VaultLock = Platform.OS === "android" ? requireOptionalNativeModule<Native>("VaultLock") : null;
