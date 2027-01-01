/** Which pages count as the money pages: amounts stay shown while the person moves between them, and only there. */
export const MONEY_SECTIONS = ["finance", "deals", "business", "property", "stays", "workers"] as const;

export function isMoneyPath(path: string | null | undefined): boolean {
  const m = /^\/command-centre\/([^/?#]+)(?:[/?#]|$)/.exec(path || "");
  return Boolean(m) && (MONEY_SECTIONS as readonly string[]).includes(m![1]);
}

/**
 * Whether losing the window's focus should hide the amounts. It should when the person went to another program.
 * It should not when focus only moved into a frame of the page, or into a native file or date picker the page
 * opened itself: the browser doesn't say which picker is open, so the focused control is the only clue we have.
 */
export function blurHides(active: { tagName?: string; type?: string } | null | undefined): boolean {
  const tag = (active?.tagName || "").toUpperCase();
  if (tag === "IFRAME") return false;
  if (tag === "INPUT" && ["file", "date", "time", "datetime-local", "month", "week", "color"].includes((active?.type || "").toLowerCase())) return false;
  return true;
}

/** An amount while hidden: its currency stays; the figure and the sign become a fixed run of asterisks. */
export function hideAmount(v: string): string {
  const code = /[A-Z]{3}/.exec(v)?.[0];
  return v === "Hidden" ? v : code ? `${code} *****` : "*****";
}
