/**
 * Vault files on the phone.
 *
 * A file is encrypted piece by piece (vc.FILE_CHUNK bytes at a time) into the vault's own temp
 * folder in the app's private cache, uploaded from there by the phone's native uploader, and the
 * reverse on the way back. A file is never held whole in memory, so a 50 MB file is fine on a test phone.
 *
 * Decrypted copies exist only in that temp folder, only while being looked at, and the folder is
 * emptied when the vault locks or unlocks.
 */
import * as FileSystem from "expo-file-system";
import { File } from "expo-file-system/next";
import * as ImageManipulator from "expo-image-manipulator";
import { API_BASE, authHeaders, checkDownload } from "@/lib/api";
import { signRequest } from "@/lib/deviceKey";
import { safeFilename } from "@/lib/documents";
import * as vc from "./sodium";

export type Who = { token?: string | null; familyGroupId?: string | null };
export type ServerFile = vc.StoredFile & { secret_id: string; size: number; created_at: string; withheld?: boolean };
export type Usage = { vault_bytes: number; vault_limit: number; person_bytes: number; person_limit: number; file_limit: number };
export type PickedFile = { uri: string; name: string; mime: string; size: number };

const TEMP = `${FileSystem.cacheDirectory}vault-tmp/`;
// Copies handed to another app (Share). That app reads them after this one goes to the background,
// which locks the vault, so they're cleared at the next unlock instead.
const SHARED = `${FileSystem.cacheDirectory}vault-shared/`;
const PIECE = vc.FILE_CHUNK + vc.FILE_CHUNK_OVERHEAD;

/** Empty the vault's temp folder on lock and after viewing; at unlock, shared copies too (and any crash leftovers). */
export async function clearVaultTemp(alsoShared = false) {
  await FileSystem.deleteAsync(TEMP, { idempotent: true }).catch(() => undefined);
  if (alsoShared) await FileSystem.deleteAsync(SHARED, { idempotent: true }).catch(() => undefined);
}

/** A copy of a decrypted file for another app to read, kept until the next unlock. */
export async function shareCopy(uri: string, name: string): Promise<string> {
  const dir = `${SHARED}${Date.now()}/`;
  await FileSystem.makeDirectoryAsync(dir, { intermediates: true });
  const target = `${dir}${inAddress(name)}`;
  await FileSystem.copyAsync({ from: uri, to: target });
  return target;
}

/** Locking wipes the vault key in place: stop rather than encrypt or decrypt with a wiped key. */
function stillUnlocked(vaultKey: Uint8Array) {
  if (!vaultKey.some((b) => b !== 0)) throw new Error("The vault locked. Unlock it and try again.");
}

/** Delete a picked file's own copy in the cache (the pickers copy what was chosen). Never anything outside the cache. */
export async function forgetPicked(uri: string) {
  if (FileSystem.cacheDirectory && uri.startsWith(FileSystem.cacheDirectory)) {
    await FileSystem.deleteAsync(uri, { idempotent: true }).catch(() => undefined);
  }
}

async function tempFolder(name: string): Promise<string> {
  const dir = `${TEMP}${name}/`;
  await FileSystem.makeDirectoryAsync(dir, { intermediates: true });
  return dir;
}

async function headers(method: string, path: string, who: Who): Promise<Record<string, string>> {
  const h = authHeaders(who.token, who.familyGroupId);
  const proof = who.token ? await signRequest(method, `${API_BASE}/vault${path}`).catch(() => null) : null;
  if (proof) h["X-Session-Proof"] = proof;
  return h;
}

/**
 * A file's name as part of a file:// address, encoded, so names with spaces work
 * ("Photo 2026-12-12 20.11.jpeg", "My passport.pdf"); on disk the file keeps its real name.
 *
 * Only the older FileSystem functions are given such addresses. The newer `File` class decodes an
 * address and rebuilds it with the spaces left raw, which its native side then refuses (expo-file-system
 * 18), so `File` is only ever used on names without spaces: upload.bin, download.bin, plain.bin,
 * source.bin.
 */
function inAddress(name: string): string {
  return encodeURIComponent(safeFilename(name, "file"));
}

/** A `File` for a picked file, copied first to a plain name if its address has anything to escape. */
async function readable(uri: string, dir: string): Promise<File> {
  if (!/%|\s/.test(uri)) return new File(uri);
  const copy = `${dir}source.bin`;
  await FileSystem.copyAsync({ from: uri, to: copy });
  return new File(copy);
}

const breathe = () => new Promise((r) => setTimeout(r, 0));

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(n < 10 * 1024 * 1024 ? 1 : 0)} MB`;
  return `${(n / 1024 / 1024 / 1024).toFixed(1)} GB`;
}

/** A small picture for the list, made on the phone and encrypted like the file. */
async function thumbnailOf(picked: PickedFile): Promise<Uint8Array | null> {
  if (!picked.mime.startsWith("image/")) return null;
  try {
    const t = await ImageManipulator.manipulateAsync(picked.uri, [{ resize: { width: 240 } }], {
      compress: 0.6,
      format: ImageManipulator.SaveFormat.JPEG,
      base64: true,
    });
    await forgetPicked(t.uri);
    const s = await vc.loadSodium();
    const bytes = vc.unb64(s, t.base64 || "");
    return bytes.length && bytes.length < 60 * 1024 ? bytes : null;
  } catch {
    return null;
  }
}

/**
 * The real size of each picked file on the phone. The camera reports the size of the photo it took,
 * not of the compressed copy it hands over, so a picker's own figure can be ten times too big.
 */
export async function measured(picked: PickedFile[]): Promise<PickedFile[]> {
  return Promise.all(
    picked.map(async (p) => {
      const info = await FileSystem.getInfoAsync(p.uri).catch(() => null);
      return info?.exists && typeof info.size === "number" ? { ...p, size: info.size } : p;
    }),
  );
}

/**
 * Encrypt a picked file and upload it onto an item. `onProgress` gets 0..1 while encrypting;
 * the upload itself is handed to the phone.
 */
export async function addFile(opts: {
  vaultId: string;
  vaultKey: Uint8Array;
  keyVersion: number;
  secretId: string;
  fileId: string;
  picked: PickedFile;
  who: Who;
  onProgress?: (fraction: number) => void;
}): Promise<ServerFile> {
  const { vaultId, vaultKey, keyVersion, secretId, fileId, picked, who, onProgress } = opts;
  const s = await vc.loadSodium();
  const thumb = await thumbnailOf(picked);
  const dir = await tempFolder(fileId);
  const out = new File(`${dir}upload.bin`);
  let fileKey: Uint8Array | null = null;
  try {
    const src = await readable(picked.uri, dir);
    // The bytes actually encrypted, which is what the list shows and the server counts.
    const size = src.size ?? picked.size;
    stillUnlocked(vaultKey);
    const made = vc.newFile(s, vaultKey, vaultId, keyVersion, fileId, { name: picked.name, mime: picked.mime, size }, thumb);
    fileKey = made.fileKey;
    const body = made.body;
    if (out.exists) out.delete();
    out.create();
    const reader = src.open();
    const writer = out.open();
    try {
      const pieces = Math.max(1, Math.ceil(size / vc.FILE_CHUNK));
      for (let i = 0; i < pieces; i++) {
        const plain = reader.readBytes(Math.min(vc.FILE_CHUNK, size - i * vc.FILE_CHUNK));
        writer.writeBytes(vc.encryptFileChunk(s, fileKey, fileId, i, i === pieces - 1, plain));
        plain.fill(0);
        if (i % 4 === 3) {
          onProgress?.((i + 1) / pieces);
          await breathe();
        }
      }
    } finally {
      reader.close();
      writer.close();
    }
    onProgress?.(1);
    const path = `/vaults/${vaultId}/secrets/${secretId}/files/`;
    const res = await FileSystem.uploadAsync(`${API_BASE}/vault${path}`, out.uri, {
      httpMethod: "POST",
      uploadType: FileSystem.FileSystemUploadType.MULTIPART,
      fieldName: "blob",
      mimeType: "application/octet-stream",
      parameters: Object.fromEntries(Object.entries(body).map(([k, v]) => [k, String(v)])),
      headers: await headers("POST", path, who),
    });
    await checkDownload(res.status);
    const data = JSON.parse(res.body || "{}");
    if (res.status !== 201) throw new Error(data?.error?.message || "The file couldn't be added.");
    return data as ServerFile;
  } finally {
    if (fileKey) vc.wipe(s, fileKey);
    await FileSystem.deleteAsync(dir, { idempotent: true }).catch(() => undefined);
    await forgetPicked(picked.uri);
  }
}

/** Name, type and thumbnail of each file, for the item's list. */
export async function describeFiles(vaultId: string, vaultKey: Uint8Array, files: ServerFile[]) {
  const s = await vc.loadSodium();
  return files.map((f) => {
    if (f.withheld) return { file: f, meta: null, thumb: null };
    const key = vc.openFileKey(s, vaultKey, vaultId, f);
    try {
      const thumb = vc.openFileThumb(s, key, f);
      return { file: f, meta: vc.openFileMeta(s, key, f), thumb: thumb ? `data:image/jpeg;base64,${vc.b64(s, thumb)}` : null };
    } finally {
      vc.wipe(s, key);
    }
  });
}

/** Download a file and decrypt it into the temp folder, under its real name. Returns its file:// address. */
export async function openFile(opts: {
  vaultId: string;
  vaultKey: Uint8Array;
  file: ServerFile;
  meta: vc.FileMeta;
  who: Who;
  onProgress?: (fraction: number) => void;
}): Promise<string> {
  const { vaultId, vaultKey, file, meta, who, onProgress } = opts;
  const s = await vc.loadSodium();
  const dir = await tempFolder(file.id);
  const encUri = `${dir}download.bin`;
  const path = `/vaults/${vaultId}/files/${file.id}/`;
  const res = await FileSystem.downloadAsync(`${API_BASE}/vault${path}`, encUri, { headers: await headers("GET", path, who) });
  if (res.status === 503) await FileSystem.deleteAsync(encUri, { idempotent: true });
  await checkDownload(res.status);
  if (res.status !== 200) {
    await FileSystem.deleteAsync(encUri, { idempotent: true });
    throw new Error(res.status === 403 ? "Confirm it's you to open this file." : "The file couldn't be downloaded.");
  }
  stillUnlocked(vaultKey);
  const fileKey = vc.openFileKey(s, vaultKey, vaultId, file);
  const plainFile = new File(`${dir}plain.bin`);
  const enc = new File(encUri);
  try {
    if (plainFile.exists) plainFile.delete();
    plainFile.create();
    const total = enc.size ?? 0;
    const pieces = Math.max(1, Math.ceil(total / PIECE));
    const reader = enc.open();
    const writer = plainFile.open();
    try {
      for (let i = 0; i < pieces; i++) {
        const piece = reader.readBytes(Math.min(PIECE, total - i * PIECE));
        writer.writeBytes(vc.decryptFileChunk(s, fileKey, file.id, i, i === pieces - 1, piece));
        if (i % 4 === 3) {
          onProgress?.((i + 1) / pieces);
          await breathe();
        }
      }
    } finally {
      reader.close();
      writer.close();
    }
    // Give it its real name, so a saved or shared copy is called what it was.
    const named = `${dir}${inAddress(meta.name)}`;
    await FileSystem.moveAsync({ from: plainFile.uri, to: named });
    return named;
  } catch (err) {
    if (plainFile.exists) plainFile.delete();
    throw err;
  } finally {
    vc.wipe(s, fileKey);
    if (enc.exists) enc.delete();
  }
}

/** Delete a file's decrypted copy (and anything else for it) from the temp folder. */
export async function closeFile(fileId: string) {
  await FileSystem.deleteAsync(`${TEMP}${fileId}/`, { idempotent: true }).catch(() => undefined);
}

/** The temp folder for a PDF's rendered pages. */
export async function pageFolder(fileId: string): Promise<string> {
  return tempFolder(`${fileId}/pages`);
}
