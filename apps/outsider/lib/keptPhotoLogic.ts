/**
 * Android can close the app while the camera is open (always, a minute after "Only this time"). What the photo was for is
 * noted before the camera opens, so the app can hand the photo back when it starts again. The family and Circle
 * apps have the same file.
 */
export type PhotoNote = {
  /** The part of the app that asked, such as "docs:Property:<id>". */
  key: string;
  /** What the person calls it. */
  label: string;
  /** Where they were, as a link. */
  place: string | null;
  user: string;
  at: number;
  /** For the vault: the picture isn't shown outside it. */
  secret?: boolean;
};
export type CameraPhoto = { uri: string; width: number; height: number; mimeType?: string; fileSize?: number; fileName?: string | null };
type Result = { canceled?: boolean; assets?: CameraPhoto[] | null } | { code: string };

export type KeptPhoto = { note: PhotoNote; photo: CameraPhoto };

export const NOTE_KEPT_MS = 60 * 60 * 1000;

export function readNote(text: string | null): PhotoNote | null {
  if (!text) return null;
  try {
    const n = JSON.parse(text) as PhotoNote;
    return n && typeof n.key === "string" && typeof n.user === "string" && typeof n.at === "number" ? n : null;
  } catch {
    return null;
  }
}

/** A photo found earlier and not yet used. */
export function readKept(text: string | null): KeptPhoto | null {
  if (!text) return null;
  try {
    const k = JSON.parse(text) as KeptPhoto;
    const note = readNote(JSON.stringify(k?.note ?? null));
    return note && typeof k.photo?.uri === "string" ? { note, photo: k.photo } : null;
  } catch {
    return null;
  }
}

/** The photo the camera left behind, if there is one. */
export function photoIn(results: Result[] | Result | null | undefined): CameraPhoto | null {
  const list = Array.isArray(results) ? results : results ? [results] : [];
  for (const r of list) if ("assets" in r && !r.canceled && r.assets?.length) return r.assets[0];
  return null;
}

/** What the camera wrote after the note was made: the newest file that isn't empty (one is made, empty, before the camera opens). */
export function newestSince(files: { uri: string; size: number; at: number }[], since: number): string | null {
  const ours = files.filter((f) => f.size > 0 && f.at >= since).sort((a, b) => b.at - a.at);
  return ours[0]?.uri ?? null;
}

/** Only the person who took it gets it back, and only soon after. */
export function belongs(note: PhotoNote, user: string | null | undefined, now: number): boolean {
  return Boolean(user) && note.user === user && now >= note.at && now - note.at < NOTE_KEPT_MS;
}
