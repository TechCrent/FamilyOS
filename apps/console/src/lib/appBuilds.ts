/** Sending out a new version of a phone app: the file goes up in pieces, then it is published. */
import { API_BASE, apiFetch, authFetch } from "./api";
import { getFamilyGroupId, getToken } from "./session";
import { nextPiece } from "./uploadPieces";

export type AppName = "family" | "circle" | "familyai";
export type AppBuild = { version_code: number; version: string; notes: string; size: number; published_at: string };
export type AppRow = { app: AppName; name: string; build: AppBuild | null };

/** A dropped connection is tried again this many times in a row before giving up. */
const TRIES = 4;
const WAIT_MS = 1500;

const ctx = () => ({ token: getToken(), familyGroupId: getFamilyGroupId() });
const sleep = (ms: number) => new Promise((done) => setTimeout(done, ms));

export const loadBuilds = () => apiFetch<AppRow[]>("/apps/builds/", ctx());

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
export async function publishBuild({ app, file, notes, onProgress, signal }: {
  app: AppName; file: File; notes: string; onProgress: (sent: number) => void; signal: AbortSignal;
}): Promise<AppBuild> {
  const { upload, piece } = await apiFetch<{ upload: string; piece: number }>("/apps/builds/upload/", {
    method: "POST", ...ctx(), body: JSON.stringify({ app, size: file.size }),
  });
  let sent = 0;
  for (let next = nextPiece(sent, file.size, piece); next; next = nextPiece(sent, file.size, piece)) {
    // The server says how much it has, so a piece whose answer was lost is never added twice.
    sent = await sendPiece(upload, next.from, file.slice(next.from, next.to), signal);
    onProgress(sent);
  }
  return apiFetch<AppBuild>(`/apps/builds/upload/${upload}/publish/`, { method: "POST", ...ctx(), body: JSON.stringify({ notes }) });
}
