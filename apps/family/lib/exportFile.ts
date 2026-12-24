import * as FileSystem from "expo-file-system";
import { openOrShare, saveToPhone } from "./fileSave";

/** An export from the server (A9, X.3): a CSV or PDF, sent as base64 with its name. */
export type ExportFile = { filename: string; content_type: string; base64: string };

/** Keep it on the phone (Downloads/FamilyOS on Android, Files on iPhone). Returns where it went. */
export async function keepExport(file: ExportFile): Promise<string | null> {
  const folder = `${FileSystem.cacheDirectory}exports/${Date.now()}/`;
  await FileSystem.makeDirectoryAsync(folder, { intermediates: true });
  const uri = `${folder}${file.filename}`;
  await FileSystem.writeAsStringAsync(uri, file.base64, { encoding: FileSystem.EncodingType.Base64 });
  try {
    return await saveToPhone(uri, file.filename, file.content_type, file.filename.replace(/\.[^.]+$/, ""));
  } catch {
    await openOrShare(uri, file.content_type, file.filename);
    return "shared";
  }
}
