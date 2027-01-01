/** Reading a file on this phone so it can be shown inside the app (design/FilePreview.tsx). */
import * as FileSystem from "expo-file-system";
import { VaultPdf } from "@/modules/vault-pdf";

const ROOT = "previews/";
/** Longer text files open in another app instead. */
const MAX_TEXT_BYTES = 400 * 1024;
const MAX_TEXT_SHOWN = 60_000;

export type PdfPages = { count: number; page: (index: number, width: number) => Promise<{ uri: string; ratio: number }>; close: () => void };

/** Pages drawn earlier, left behind when the app was closed on them. */
export async function clearPreviews(): Promise<void> {
  await FileSystem.deleteAsync(`${FileSystem.cacheDirectory}${ROOT}`, { idempotent: true }).catch(() => undefined);
}

/** The PDF's pages, drawn one at a time as they are needed; null where this app can't read PDFs. */
export async function openPdf(uri: string): Promise<PdfPages | null> {
  const reader = VaultPdf;
  if (!reader) return null;
  const count = await reader.pageCount(uri);
  const folder = `${FileSystem.cacheDirectory}${ROOT}${Date.now()}/`;
  await FileSystem.makeDirectoryAsync(folder, { intermediates: true });
  return {
    count,
    page: async (index, width) => {
      const out = `${folder}page-${index}.png`;
      const size = await reader.renderPage(uri, index, Math.min(1600, Math.round(width)), out);
      return { uri: out, ratio: size.width / size.height };
    },
    close: () => void FileSystem.deleteAsync(folder, { idempotent: true }).catch(() => undefined),
  };
}

/** Nothing to hold on a phone: the file is already in the app's cache. */
export async function holdFile(uri: string): Promise<{ uri: string; letGo: () => void }> {
  return { uri, letGo: () => undefined };
}

/** The start of a text file, or null when it is too long to show here. */
export async function readText(uri: string): Promise<string | null> {
  const info = await FileSystem.getInfoAsync(uri);
  if (!info.exists) throw new Error("This file isn't on the phone any more.");
  if (info.size > MAX_TEXT_BYTES) return null;
  return (await FileSystem.readAsStringAsync(uri)).slice(0, MAX_TEXT_SHOWN);
}
