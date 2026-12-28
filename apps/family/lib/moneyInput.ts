// Typing money: the box shows "1,234.50" but the value kept is always the plain "1234.50".
// Kept identical in the family app and the console (apps/console/src/lib/moneyInput.ts).

export const MONEY_DECIMALS = 2;

/** Plain text from anything typed or pasted: "GHS 1,234.5" -> "1234.5", ".5" -> "0.5". Keeps one dot and at most `decimals` decimals.
 * A minus in front stays, so an overdrawn amount never turns into money: the server says where one isn't allowed. */
export function cleanMoney(raw: string, decimals: number = MONEY_DECIMALS): string {
  const minus = /^[^0-9.]*-/.test(String(raw ?? "")) ? "-" : "";
  const text = String(raw ?? "").replace(/[^0-9.]/g, "");
  const dot = text.indexOf(".");
  let whole = dot === -1 ? text : text.slice(0, dot);
  const frac = dot === -1 ? "" : text.slice(dot + 1).replace(/\./g, "").slice(0, Math.max(0, decimals));
  whole = whole.replace(/^0+(?=\d)/, "");
  if (dot !== -1 && decimals > 0) {
    if (whole === "") whole = "0";
    return `${minus}${whole}.${frac}`;
  }
  return minus + whole;
}

/** "1234.5" -> "1,234.5". Plain text in, display text out. Never adds or drops digits. */
export function groupMoney(plain: string): string {
  const dot = plain.indexOf(".");
  const whole = dot === -1 ? plain : plain.slice(0, dot);
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return dot === -1 ? grouped : `${grouped}${plain.slice(dot)}`;
}

/** Plain text kept in a stored value -> text shown in the box. */
export function displayMoney(value: string | number | null | undefined, decimals: number = MONEY_DECIMALS): string {
  if (value === null || value === undefined) return "";
  return groupMoney(cleanMoney(String(value), decimals));
}

function caretFor(display: string, count: number): number {
  if (count <= 0) return 0;
  let seen = 0;
  for (let i = 0; i < display.length; i += 1) {
    if (display[i] !== ",") seen += 1;
    if (seen === count) return i + 1;
  }
  return display.length;
}

/**
 * One edit of the box. `previous` is what the box showed, `next` what it shows after the keystroke or paste,
 * `caret` where the cursor is in `next`. Returns the plain value, the text to show, and where the cursor goes.
 */
export function editMoney(previous: string, next: string, caret: number | null | undefined, decimals: number = MONEY_DECIMALS) {
  const at = Math.min(Math.max(caret ?? next.length, 0), next.length);
  let count = next.slice(0, at).replace(/[^0-9.-]/g, "").length;
  let text = next;
  // Deleting a comma deletes nothing the person can see: take the digit before it instead.
  if (previous.length === next.length + 1 && previous.replace(/,/g, "") === next.replace(/,/g, "")) {
    const removed = previous.length - next.length === 1 && previous[at] === "," ;
    if (removed && count > 0) {
      const digits = next.replace(/,/g, "");
      const cut = count - 1;
      text = digits.slice(0, cut) + digits.slice(cut + 1);
      count = cut;
    }
  }
  const plain = cleanMoney(text, decimals);
  // A typed leading "." became "0.": the cursor is one further on.
  if (/^\./.test(text.replace(/[^0-9.]/g, "")) && plain.startsWith("0.") && count > 0) count += 1;
  const display = groupMoney(plain);
  return { plain, display, caret: caretFor(display, Math.min(count, plain.length)) };
}

/** A number from plain or grouped text, or null when it is not an amount. For checks before sending. */
export function moneyNumber(text: string | null | undefined): number | null {
  const plain = cleanMoney(String(text ?? ""), 12);
  if (plain === "" || plain === "-") return null;
  const n = Number(plain);
  return Number.isFinite(n) ? n : null;
}

/** Where the cursor ended up, worked out from what changed (for boxes that don't report it with the text). */
export function inferCaret(previous: string, next: string): number {
  let prefix = 0;
  const max = Math.min(previous.length, next.length);
  while (prefix < max && previous[prefix] === next[prefix]) prefix += 1;
  let suffix = 0;
  while (suffix < max - prefix && previous[previous.length - 1 - suffix] === next[next.length - 1 - suffix]) suffix += 1;
  return next.length - suffix;
}
