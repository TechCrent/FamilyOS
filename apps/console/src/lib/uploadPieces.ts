/** The next part of a file to send, or null when it is all there. */
export function nextPiece(sent: number, size: number, piece: number): { from: number; to: number } | null {
  if (sent >= size || piece <= 0) return null;
  return { from: sent, to: Math.min(size, sent + piece) };
}

const MB = 1024 * 1024;
/** "87 MB", and "1.5 GB" from a gigabyte up. */
export const megabytes = (bytes: number) => (bytes <= 0 ? "0 MB" : bytes >= 1024 * MB ? `${(bytes / (1024 * MB)).toFixed(1)} GB` : `${Math.max(1, Math.round(bytes / MB))} MB`);
