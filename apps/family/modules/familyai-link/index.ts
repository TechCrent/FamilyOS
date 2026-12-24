import { Platform } from "react-native";
import { requireOptionalNativeModule } from "expo-modules-core";

/** The family app's link service for the FamilyAI app (FamilyAI stage 3; ADR 0005, C2). Android only. */
type Native = {
  setLink(apiBase: string, secret: string, deviceId: string): void;
  clearLink(): void;
  hasLink(): boolean;
};

const native = Platform.OS === "android" ? requireOptionalNativeModule<Native>("FamilyAILink") : null;

export function setLink(apiBase: string, secret: string, deviceId: string) {
  native?.setLink(apiBase, secret, deviceId);
}

export function clearLink() {
  native?.clearLink();
}

export function hasLink(): boolean {
  return native?.hasLink() ?? false;
}
