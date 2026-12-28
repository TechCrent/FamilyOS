import { requireOptionalNativeModule } from "expo-modules-core";

export type UpdateState = {
  phase: "idle" | "downloading" | "ready" | "failed";
  done: number;
  total: number;
  /** Which file this is about (its SHA-256). */
  sha256: string;
  /** Why it failed: "network", "refused", "gone", "paused", "space" or "wrong". */
  why: string;
};

type AppUpdater = {
  installed(): { code: number; name: string };
  /** "arm64-v8a" (64-bit) or "armeabi-v7a" (32-bit); empty when it is neither. Missing in older builds. */
  abi?(): string;
  state(): UpdateState;
  /** `link` opens the update page from the notification. */
  start(url: string, headers: Record<string, string>, size: number, sha256: string, title: string, link: string): void;
  cancel(): void;
  canInstall(): boolean;
  /** Android's own page where this app is allowed to install updates. */
  allowInstalls(): void;
  install(): boolean;
  /** A notice that there is a new version. */
  tell(title: string, text: string, link: string): void;
  addListener(event: "change", listener: (state: UpdateState) => void): { remove(): void };
};

/** The app's own Android module; null on iPhone or an older build. */
export const AppUpdater = requireOptionalNativeModule<AppUpdater>("AppUpdater");
