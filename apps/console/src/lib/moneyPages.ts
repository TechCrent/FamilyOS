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

/** Colour and sign, as everywhere in Finance: + and green for money in, − and red for money out, none for the rest. */
export type Tone = "in" | "out" | "move";

/** "GHS 1,200.00", or "Hidden" when the server left the amount out. */
export function amountText(value: string | null | undefined, currency: string): string {
  if (value === null || value === undefined) return "Hidden";
  const n = Number(value);
  return Number.isFinite(n) ? `${currency} ${n.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : String(value);
}

/** A profit is green, a loss red, nothing at all neutral. */
export function signTone(value: string | null | undefined): Tone {
  const n = Number(value ?? 0);
  return n > 0 ? "in" : n < 0 ? "out" : "move";
}

/** "+GHS 3,000.00" or "−GHS 500.00": the sign always goes with the colour, so it never depends on colour alone. */
export function toned(value: string | null | undefined, currency: string, tone: Tone): string {
  if (value === null || value === undefined) return "Hidden";
  const text = amountText(String(value).replace(/^-/, ""), currency);
  return tone === "in" ? `+${text}` : tone === "out" ? `−${text}` : text;
}

/** The console's colour classes; none for a neutral amount. */
export const toneClass = (tone: Tone): string => (tone === "in" ? "money-in" : tone === "out" ? "money-out" : "");

/** An amount while hidden: its currency stays; the figure and the sign become a fixed run of asterisks. */
export function hideAmount(v: string): string {
  const code = /[A-Z]{3}/.exec(v)?.[0];
  return v === "Hidden" ? v : code ? `${code} *****` : "*****";
}

/** Hides every amount inside a sentence: "repaid GHS 1,500.00" becomes "repaid GHS *****". */
export const maskFigures = (text: string): string => text.replace(/(?:[A-Z]{3} )?\d[\d,]*\.\d{2}(?![\d%])/g, hideAmount);

/** How long a picker the page opened may keep the focus before the amounts are hidden anyway. */
export const PICKER_MS = 60_000;

/** For `blurHides` false: whether it is time to hide after all. A frame of the page keeps the window's focus, so losing that means the person left. */
export function hidesLater(o: { inFrame: boolean; windowFocused: boolean; awayMs: number }): boolean {
  return !o.windowFocused && (o.inFrame || o.awayMs >= PICKER_MS);
}
