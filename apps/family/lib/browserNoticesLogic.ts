/** What Home offers about notices in this browser: to switch them on, to open Me for the iPhone steps, or nothing. */
export type BrowserOffer = "turn-on" | "steps" | null;

export function browserOffer(o: { key: string; on: boolean; canNotify: boolean; iPhone: boolean }): BrowserOffer {
  if (o.on || !o.key) return null;
  if (o.canNotify) return "turn-on";
  return o.iPhone ? "steps" : null; // an iPhone allows notices only once the app is on its home screen
}
