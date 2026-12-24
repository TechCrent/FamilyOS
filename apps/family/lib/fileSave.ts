import { PermissionsAndroid, Platform } from "react-native";
import { DownloadsSaver } from "@/modules/downloads-saver";
import { extensionOf, mimeFor, withExtension } from "./fileKinds";
import * as FileSystem from "expo-file-system";
import * as Sharing from "expo-sharing";
import * as SecureStore from "expo-secure-store";
import { checkDownload, fileUrl } from "./api";
import { safeFilename } from "./documents";

/** Where "Save to phone" puts files on Android, once the person has chosen a folder (older builds only). */
const SAVE_FOLDER_KEY = "fos.saveFolder.v1";
/** The app's own folder inside the phone's Downloads, made the first time something is saved. */
export const DOWNLOADS_FOLDER = "FamilyOS";

type Who = { token?: string | null; familyGroupId?: string | null } | null | undefined;

/**
 * Download a document through the same audited endpoint as the console (every download is
 * recorded), into a fresh folder in the app's cache so the file keeps its real name.
 */
export async function fetchDocument(documentId: string, filename: string, session: Who, contentType?: string | null): Promise<string> {
  await clearOldCopies("documents/");
  const folder = `${FileSystem.cacheDirectory}documents/${Date.now()}/`;
  await FileSystem.makeDirectoryAsync(folder, { intermediates: true });
  const target = `${folder}${safeFilename(withExtension(filename, contentType))}`;
  const res = await FileSystem.downloadAsync(await fileUrl(`/documents/${documentId}/download/`, session?.token, session?.familyGroupId), target);
  await checkDownload(res.status);
  if (res.status !== 200) throw new Error(res.status === 403 ? "You can't open this document." : "The file could not be downloaded.");
  return res.uri;
}

/** Copies opened more than a day ago are removed, so opened files don't pile up in the cache. */
export async function clearOldCopies(sub: string, olderThanMs = 24 * 3600 * 1000) {
  const root = `${FileSystem.cacheDirectory}${sub}`;
  try {
    const names = await FileSystem.readDirectoryAsync(root);
    const cutoff = Date.now() - olderThanMs;
    await Promise.all(names.filter((n) => /^\d+$/.test(n) && Number(n) < cutoff)
      .map((n) => FileSystem.deleteAsync(`${root}${n}`, { idempotent: true }).catch(() => undefined)));
  } catch {
    // Nothing opened yet.
  }
}

/** Hand the file to the phone's apps: a viewer, WhatsApp, email, Drive. */
export async function openOrShare(uri: string, mimeType: string | undefined, title: string) {
  if (!(await Sharing.isAvailableAsync())) throw new Error("This phone can't open files from apps.");
  await Sharing.shareAsync(uri, { mimeType: mimeType || undefined, dialogTitle: title });
}

async function chooseFolder(): Promise<string | null> {
  const SAF = FileSystem.StorageAccessFramework;
  const asked = await SAF.requestDirectoryPermissionsAsync(SAF.getUriForDirectoryInRoot("Download"));
  if (!asked.granted) return null;
  await SecureStore.setItemAsync(SAVE_FOLDER_KEY, asked.directoryUri);
  return asked.directoryUri;
}

/**
 * Keep a copy on the phone, in Downloads/FamilyOS (made the first time), named by the
 * document's title with its own extension. No folder to choose: Android 10 and newer need no
 * permission for it; older Android asks for storage once. iPhone: the share sheet's "Save to Files".
 * Returns where it went, or null if the person said no.
 */
export async function saveToPhone(uri: string, filename: string, mimeType: string | undefined, title?: string): Promise<string | null> {
  if (Platform.OS !== "android") {
    await openOrShare(uri, mimeType, "Save to Files");
    return "Files";
  }
  const ext = extensionOf(filename);
  const stem = safeFilename(title || "").trim() || safeFilename(filename).replace(/\.[^.]+$/, "") || "document";
  if (DownloadsSaver) {
    if (DownloadsSaver.needsStoragePermission()) {
      const answer = await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.WRITE_EXTERNAL_STORAGE, {
        title: "Save files to this phone",
        message: "FamilyOS keeps saved documents in a FamilyOS folder in Downloads.",
        buttonPositive: "Allow",
        buttonNegative: "Not now",
      });
      if (answer !== PermissionsAndroid.RESULTS.GRANTED) return null;
    }
    return DownloadsSaver.save(uri, ext ? `${stem}.${ext}` : stem, mimeFor(filename, mimeType), DOWNLOADS_FOLDER);
  }
  // An older build of the app without its own saver: the folder picker.
  const SAF = FileSystem.StorageAccessFramework;
  // Saved under the document's title (the stored file name can be a camera's random code); the
  // folder's app adds the extension from the type, and "(1)" if the name is taken.
  const base = safeFilename(title || "").trim() || safeFilename(filename).replace(/\.[^.]+$/, "") || "document";
  const data = await FileSystem.readAsStringAsync(uri, { encoding: FileSystem.EncodingType.Base64 });
  let folder = await SecureStore.getItemAsync(SAVE_FOLDER_KEY);
  for (let attempt = 0; attempt < 2; attempt++) {
    if (!folder) folder = await chooseFolder();
    if (!folder) return null;
    try {
      const target = await SAF.createFileAsync(folder, base, mimeType || "application/octet-stream");
      await FileSystem.writeAsStringAsync(target, data, { encoding: FileSystem.EncodingType.Base64 });
      return decodeURIComponent(folder.split("%3A").pop() || "the folder you chose");
    } catch {
      // The folder was removed or the permission withdrawn: ask once more.
      await SecureStore.deleteItemAsync(SAVE_FOLDER_KEY);
      folder = null;
    }
  }
  throw new Error("The file couldn't be saved on this phone.");
}

/** True when the next save on this phone will ask which folder to use (Android, first time). */
export async function needsSaveFolder(): Promise<boolean> {
  return Platform.OS === "android" && !DownloadsSaver && !(await SecureStore.getItemAsync(SAVE_FOLDER_KEY));
}

/** Forget the chosen folder, so the next save asks again. */
export async function forgetSaveFolder() {
  await SecureStore.deleteItemAsync(SAVE_FOLDER_KEY);
}
