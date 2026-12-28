import { saveToPhone } from "./fileSave";

export type ExportFile = { filename: string; content_type: string; base64: string };

/** Saves an export with the browser's own downloads. */
export async function keepExport(file: ExportFile): Promise<string | null> {
  const bytes = Uint8Array.from(atob(file.base64), (c) => c.charCodeAt(0));
  const uri = URL.createObjectURL(new Blob([bytes], { type: file.content_type }));
  setTimeout(() => URL.revokeObjectURL(uri), 60_000);
  return saveToPhone(uri, file.filename, file.content_type);
}
