/** The next part of a file to send, or null when it is all there. */
export function nextPiece(sent: number, size: number, piece: number): { from: number; to: number } | null {
  if (sent >= size || piece <= 0) return null;
  return { from: sent, to: Math.min(size, sent + piece) };
}

export const megabytes = (bytes: number) => `${Math.max(1, Math.round(bytes / (1024 * 1024)))} MB`;
