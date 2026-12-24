import { requireOptionalNativeModule } from "expo-modules-core";

type DownloadsSaver = {
  needsStoragePermission(): boolean;
  save(sourceUri: string, fileName: string, mimeType: string, folder: string): Promise<string>;
};

/** The app's own Android module (android/.../DownloadsSaverModule.kt); null on iPhone or an older build. */
export const DownloadsSaver = requireOptionalNativeModule<DownloadsSaver>("DownloadsSaver");
