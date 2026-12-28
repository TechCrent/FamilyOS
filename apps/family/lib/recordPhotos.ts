/** Photos on a family story or an archive item: where they live on the server and how a batch is kept in order. */

export const MAX_RECORD_PHOTOS = 10;
export const LONGEST_SIDE = 2048;

export type RecordPhoto = { id: string; caption: string; position: number; full_available: boolean };
/** "archive" is an archive item, "accounts" a story. */
export type RecordKind = "archive" | "accounts";

export const photosPath = (kind: RecordKind, recordId: string) => `/families/${kind}/${recordId}/photos/`;
export const photoPath = (kind: RecordKind, recordId: string, photoId: string, size: "preview" | "full" = "preview") =>
  `${photosPath(kind, recordId)}${photoId}/${size === "full" ? "?size=full" : ""}`;

export type QueuedPhoto = { key: string; uri: string; caption: string; state: "waiting" | "sending" | "done" | "failed"; problem?: string };

/** How many more photos can still be added. */
export const roomLeft = (have: number, queued: number) => Math.max(0, MAX_RECORD_PHOTOS - have - queued);

/** The shrink step for a picked photo: only the longer side is set, so the shape is kept; null when it is small enough. */
export function shrinkTo(width: number, height: number): { width: number } | { height: number } | null {
  if (Math.max(width, height) <= LONGEST_SIDE) return null;
  return width >= height ? { width: LONGEST_SIDE } : { height: LONGEST_SIDE };
}

/** What still has to go to the server, in the order it was chosen. */
export const toSend = (queue: QueuedPhoto[]) => queue.filter((q) => q.state !== "done");

/** A line for the bottom of the list: nothing while idle, else how far it got. */
export function queueLine(queue: QueuedPhoto[]): string | null {
  if (!queue.length) return null;
  const done = queue.filter((q) => q.state === "done").length;
  if (queue.some((q) => q.state === "sending")) return `Adding photo ${done + 1} of ${queue.length}…`;
  if (queue.some((q) => q.state === "failed")) return `${done} of ${queue.length} added. Try again for the rest.`;
  return done === queue.length ? "All added" : null;
}
