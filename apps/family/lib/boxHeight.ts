/**
 * How tall a message box may grow before it scrolls inside itself: `lines` lines of text (they get taller with the
 * phone's font size) plus its padding, but never more than `share` of the window, so a short screen with the keyboard
 * open still has room for the chat above it.
 */
export function boxMaxHeight(opts: { fontSize: number; lineHeight?: number; padding: number; fontScale: number; windowHeight: number; lines?: number; share?: number }): number {
  const { fontSize, lineHeight, padding, fontScale, windowHeight, lines = 6, share = 0.35 } = opts;
  const line = (lineHeight ?? fontSize * 1.4) * Math.max(1, fontScale);
  const wanted = Math.round(line * lines + padding);
  const room = Math.round(windowHeight * share);
  // Never below two lines, however small the window is.
  return Math.max(Math.round(line * 2 + padding), Math.min(wanted, room));
}
