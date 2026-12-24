/**
 * Photos, files and voice notes in a chat. Files open
 * only through the chat they were sent in, never through Documents.
 */
import * as FileSystem from "expo-file-system";
import * as Sharing from "expo-sharing";
import { apiUpload, checkDownload, fileUrl } from "./api";

type Who = { token?: string | null; familyGroupId?: string | null } | null | undefined;

export type ChatAttachment = {
  document_id: string | null; title: string | null; accessible: boolean;
  filename?: string; content_type?: string; size_bytes?: number; sent_as?: string | null;
};

/** Where a chat file is on the server; loaded through a short-lived link (§3b). */
export function chatFilePath(conversationId: string, documentId: string) {
  return `/messages/conversations/${conversationId}/files/${documentId}/`;
}

/** Store the file on the chat; the message that carries it is sent next. */
export async function uploadToChat(conversationId: string, picked: { uri: string; name: string; type: string },
  kind: "photo" | "file" | "voice_note", who: Who): Promise<string> {
  const form = new FormData();
  form.append("file", { uri: picked.uri, name: picked.name, type: picked.type } as unknown as Blob);
  form.append("title", picked.name.replace(/\.[^.]+$/, ""));
  form.append("kind", kind);
  form.append("allow_duplicate", "true");
  const made = await apiUpload<{ document: { id: string } }>(`/documents/records/Conversation/${conversationId}/`, form, who?.token, who?.familyGroupId);
  return made.document.id;
}

const EXT: Record<string, string> = {
  "application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png", "image/gif": "gif", "image/webp": "webp", "image/heic": "heic",
  "audio/mp4": "m4a", "audio/m4a": "m4a", "audio/mpeg": "mp3", "video/mp4": "mp4", "text/plain": "txt", "text/csv": "csv",
  "application/zip": "zip", "application/msword": "doc", "application/vnd.ms-excel": "xls",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
  "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
};

/** A file name that ends in its kind's extension, from its type when the name has none. */
export function withExtension(filename: string, contentType?: string | null): string {
  if (/\.[A-Za-z0-9]{1,5}$/.test(filename) || !contentType) return filename;
  const ext = EXT[contentType.split(";")[0].trim().toLowerCase()];
  return ext ? `${filename}.${ext}` : filename;
}

/** Copies opened more than a day ago are removed, so they don't pile up in the cache. */
async function clearOldCopies(olderThanMs = 24 * 3600 * 1000) {
  const root = `${FileSystem.cacheDirectory}chat/`;
  try {
    const names = await FileSystem.readDirectoryAsync(root);
    const cutoff = Date.now() - olderThanMs;
    await Promise.all(names.filter((n) => /^\d+$/.test(n) && Number(n) < cutoff)
      .map((n) => FileSystem.deleteAsync(`${root}${n}`, { idempotent: true }).catch(() => undefined)));
  } catch {
    // Nothing opened yet.
  }
}

/** Download a chat file and hand it to the phone's apps to open. */
export async function openChatFile(conversationId: string, a: ChatAttachment, who: Who) {
  if (!a.document_id) return;
  await clearOldCopies();
  const folder = `${FileSystem.cacheDirectory}chat/${Date.now()}/`;
  await FileSystem.makeDirectoryAsync(folder, { intermediates: true });
  const name = withExtension(a.filename || a.title || "file", a.content_type).replace(/[\/:*?"<>|]+/g, "_");
  const url = await fileUrl(chatFilePath(conversationId, a.document_id), who?.token, who?.familyGroupId);
  const res = await FileSystem.downloadAsync(url, `${folder}${name}`);
  await checkDownload(res.status);
  if (res.status !== 200) throw new Error("This file isn't available.");
  if (!(await Sharing.isAvailableAsync())) throw new Error("This phone can't open files from apps.");
  await Sharing.shareAsync(res.uri, { mimeType: a.content_type || undefined, dialogTitle: a.title || "File" });
}

export function sizeText(bytes?: number) {
  if (!bytes) return "";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** A short, stable name for a long file address, for a send id that stays the same on a retry. */
export function shortHash(text: string): string {
  let a = 0x811c9dc5;
  let b = 0x01000193;
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    a = Math.imul(a ^ c, 0x01000193) >>> 0;
    b = Math.imul(b ^ c, 0x5bd1e995) >>> 0;
  }
  return a.toString(36) + b.toString(36);
}
