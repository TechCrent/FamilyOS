/** When the web version offers to put itself on a phone's home screen. */
export const ASK_AGAIN_DAYS = 14;
export const ADDED = "added";

export type Phone = "iphone" | "android" | null;

/** iPads say they are Macs, but no Mac has a touch screen. */
export function phoneFrom(userAgent: string, touchPoints: number): Phone {
  if (/iPhone|iPad|iPod/.test(userAgent) || (/Macintosh/.test(userAgent) && touchPoints > 1)) return "iphone";
  return /Android/.test(userAgent) ? "android" : null;
}

/** `kept` is what this browser remembers: nothing, "added", or when they last said not now. */
export function askedLately(kept: string | null, now: number): boolean {
  if (kept === ADDED) return true;
  const at = Number(kept);
  return Boolean(kept) && Number.isFinite(at) && now - at < ASK_AGAIN_DAYS * 86_400_000;
}

/** iPhones never offer it themselves, so they get the steps. An Android browser says when it can add it. */
export function mayAsk(o: { phone: Phone; added: boolean; kept: string | null; now: number; browserOffers: boolean; busy: boolean }): boolean {
  if (!o.phone || o.added || o.busy || askedLately(o.kept, o.now)) return false;
  return o.phone === "iphone" || o.browserOffers;
}
