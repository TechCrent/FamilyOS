/** Opening and saving files in a browser. Nothing stays with the page: each file is let go of a minute after use. */
import { authHeaders, checkDownload, fileUrl } from "./api";
import { safeFilename } from "./documents";
import { withExtension } from "./fileKinds";

type Who = { token?: string | null; familyGroupId?: string | null } | null | undefined;

const LET_GO_MS = 60_000;
/** Shown in a tab of their own. Anything else, web pages and drawings included, is only ever saved: it could run as ours. */
const SAFE_TO_SHOW = /^(image\/(png|jpe?g|gif|webp|bmp|heic|heif)|application\/pdf|audio\/|video\/|text\/plain)/;

export const DOWNLOADS_FOLDER = "Downloads";

/** The file as an address inside this page (blob:). The server records the download, as for a phone. */
export async function download(path: string, session: Who): Promise<string> {
  const response = await fetch(await fileUrl(path, session?.token, session?.familyGroupId), { headers: authHeaders(session?.token, session?.familyGroupId) });
  await checkDownload(response.status);
  if (!response.ok) throw new Error(response.status === 403 ? "You can't open this." : "The file could not be downloaded.");
  const uri = URL.createObjectURL(await response.blob());
  setTimeout(() => URL.revokeObjectURL(uri), LET_GO_MS);
  return uri;
}

export async function fetchDocument(documentId: string, _filename: string, session: Who, _contentType?: string | null): Promise<string> {
  return download(`/documents/${documentId}/download/`, session);
}

export async function clearOldCopies(_sub: string, _olderThanMs?: number): Promise<void> {}

function save(uri: string, name: string): void {
  const link = document.createElement("a");
  link.href = uri;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
}

/** Opens in a new tab where that is safe; if the browser blocks the tab, or it isn't, the file is saved. */
export async function openOrShare(uri: string, mimeType: string | undefined, title: string): Promise<void> {
  const kind = (await (await fetch(uri)).blob()).type || mimeType || "";
  if (SAFE_TO_SHOW.test(kind) && window.open(uri, "_blank")) return;
  save(uri, safeFilename(withExtension(title || "file", kind || mimeType)));
}

export async function saveToPhone(uri: string, filename: string, mimeType: string | undefined, title?: string): Promise<string | null> {
  const ending = /\.[^.]+$/.exec(filename)?.[0] || "";
  const stem = title?.trim() ? safeFilename(title) : ""; // with no title the file keeps its own name
  save(uri, stem ? (ending ? `${stem}${ending}` : withExtension(stem, mimeType)) : safeFilename(filename));
  return "Downloads";
}

export async function needsSaveFolder(): Promise<boolean> {
  return false;
}

export async function forgetSaveFolder(): Promise<void> {}

