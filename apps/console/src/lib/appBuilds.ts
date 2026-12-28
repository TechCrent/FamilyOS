/** Sending out a new version of a phone app: the file goes up in pieces, then it is published. */
import { API_BASE, apiFetch, authFetch } from "./api";
import { getFamilyGroupId, getToken } from "./session";
import { nextPiece } from "./uploadPieces";

export type AppName = "family" | "circle" | "familyai";
/** The two kinds of phone we build for: 64-bit and 32-bit. */
export type Abi = "arm64-v8a" | "armeabi-v7a";
export const ABIS: { abi: Abi; label: string }[] = [{ abi: "arm64-v8a", label: "64-bit" }, { abi: "armeabi-v7a", label: "32-bit" }];
export type AppBuild = { abi: Abi; version_code: number; version: string; notes: string; size: number; published_at: string };
/** `live` is what phones get now, `waiting` is a new version that still lacks the other kind's file; `summary` says it in words. */
export type AppRow = {
  app: AppName; name: string; build: AppBuild | null; summary: string;
  live: Record<Abi, AppBuild | null>; waiting: Record<Abi, AppBuild | null>;
};
export type Published = AppBuild & { out: boolean; summary: string };

/** The file this kind of phone already has for the newest version, or null when it is still to be uploaded. While one
 *  file of a new version waits for the other, the kind without it counts as empty, whatever older version is out. */
export function newestFile(row: AppRow, abi: Abi): AppBuild | null {
  const started = ABIS.some((k) => row.waiting[k.abi]);
  return started ? row.waiting[abi] : row.live[abi];
}

/** A dropped connection is tried again this many times in a row before giving up. */
const TRIES = 4;
const WAIT_MS = 1500;

const ctx = () => ({ token: getToken(), familyGroupId: getFamilyGroupId() });
const sleep = (ms: number) => new Promise((done) => setTimeout(done, ms));

export const loadBuilds = () => apiFetch<AppRow[]>("/apps/builds/", ctx());

/** The server's uploads disk as it is now: what is free, what the app files use, what the biggest app's next pair will
 *  need (null before any upload), and what is always kept spare. */
export type Room = { total: number; free: number; apps: number; wanted: number | null; spare?: number };
export const loadRoom = () => apiFetch<Room>("/apps/builds/room/", ctx());

/** A page anyone can open for 30 days to download the family app and FamilyAI. */
export const makeLink = () => apiFetch<{ url: string; ends_at: string }>("/apps/builds/link/", { method: "POST", ...ctx() });

async function sendPiece(upload: string, offset: number, piece: Blob, signal: AbortSignal): Promise<number> {
  for (let attempt = 1; ; attempt += 1) {
    const form = new FormData();
    form.append("offset", String(offset));
    form.append("piece", piece, "piece");
    let response: Response | null = null;
    try {
      response = await authFetch(`${API_BASE}/apps/builds/upload/${upload}/`, { method: "POST", body: form, signal });
    } catch (err) {
      if (signal.aborted) throw err;
    }
    if (response?.ok) return ((await response.json()) as { received: number }).received;
    const refused = response !== null && response.status < 500;
    if (refused || attempt >= TRIES) {
      const body = (await response?.json().catch(() => null)) as { error?: { message?: string } } | null | undefined;
      throw new Error(body?.error?.message || "The upload stopped. Check your connection and try again.");
    }
    await sleep(WAIT_MS * attempt);
  }
}

/** Uploads and publishes. Password and code are asked for first, and again at the end if the upload took long. */
export async function publishBuild({ app, abi, file, notes, onProgress, signal }: {
  app: AppName; abi: Abi; file: File; notes: string; onProgress: (sent: number) => void; signal: AbortSignal;
}): Promise<Published> {
  const { upload, piece } = await apiFetch<{ upload: string; piece: number }>("/apps/builds/upload/", {
    method: "POST", ...ctx(), body: JSON.stringify({ app, abi, size: file.size }),
  });
  let sent = 0;
  for (let next = nextPiece(sent, file.size, piece); next; next = nextPiece(sent, file.size, piece)) {
    // The server says how much it has, so a piece whose answer was lost is never added twice.
    sent = await sendPiece(upload, next.from, file.slice(next.from, next.to), signal);
    onProgress(sent);
  }
  return apiFetch<Published>(`/apps/builds/upload/${upload}/publish/`, { method: "POST", ...ctx(), body: JSON.stringify({ notes }) });
}
