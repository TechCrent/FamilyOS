import { Platform } from "react-native";
import { requireOptionalNativeModule } from "expo-modules-core";

/** The family app's link service for the FamilyAI app (FamilyAI stage 3; ADR 0005, C2). Android only. */
type Native = {
  setLink(apiBase: string, secret: string, deviceId: string, account: string): void;
  clearLink(): void;
  /** Whether the service holds a working secret made for this person on this server. */
  hasLinkFor(apiBase: string, account: string): boolean;
  /** Whether the FamilyAI app is on this phone. */
  isInstalled(): boolean;
  /** Opens the FamilyAI app; false when it isn't there. */
  openApp(): boolean;
};

const native = Platform.OS === "android" ? requireOptionalNativeModule<Native>("FamilyAILink") : null;

export function setLink(apiBase: string, secret: string, deviceId: string, account: string) {
  native?.setLink(apiBase, secret, deviceId, account);
}

export function clearLink() {
  native?.clearLink();
}

/** False on a build that can't tell. */
export function aiAppInstalled(): boolean {
  return native?.isInstalled?.() ?? false;
}

export function openAiApp(): boolean {
  return native?.openApp?.() ?? false;
}

export function hasLinkFor(apiBase: string, account: string): boolean {
  return native?.hasLinkFor(apiBase, account) ?? false;
}
