import { requireOptionalNativeModule } from "expo-modules-core";

/** FamilyAI's bridge to the family app's link service, and its fingerprint key (stage 3; ADR 0005). */
export type FamilyAnswer = {
  installed: boolean;
  signed_in: boolean;
  error?: string;
  code?: string;
  device_id?: string;
  api_base?: string;
};

type Native = {
  ask(method: "status" | "code"): Promise<FamilyAnswer>;
  /** "" when the phone's lock can't be used: then the password unlocks and confirms instead. */
  unlockKey(): Promise<string>;
  /** Whether unlocking with the phone's lock (fingerprint, face or PIN) works on this phone. */
  canUseLock(): boolean;
  deleteUnlockKey(): Promise<void>;
  /** `details`: shown under the title, "" for none. */
  sign(message: string, title: string, details: string): Promise<string>;
};

export const FamilyLink = requireOptionalNativeModule<Native>("FamilyLink");
