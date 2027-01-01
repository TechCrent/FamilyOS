/**
 * The browser's own Back button, for things opened inside a page (lib/trail.ts). Each one gets its own entry in the
 * browser's history, at the same address, so Back closes it instead of leaving the page. The navigation library finds
 * its page by `state.id`, which these entries keep, and never sees a Back that only closes something.
 */
type Win = {
  history: { state: { id?: string; step?: number } | null; pushState: (s: object, t: string, u: string) => void; go: (n: number) => void };
  location: { href: string };
  addEventListener: (t: "popstate", f: (e: { stopImmediatePropagation: () => void }) => void, capture: boolean) => void;
};

export type Source = { count: () => number; closeTo: (keep: number) => void };

export function stepHistory(win: Win) {
  const sources: Source[] = [];
  /** How many of our entries the page on screen has, by the library's id for it. */
  const entries = new Map<string, number>();
  let then: (() => void) | null = null;
  const id = () => win.history.state?.id || "";
  const open = () => sources.reduce((n, s) => n + s.count(), 0);
  const closeDownTo = (keep: number) => {
    let over = open() - keep;
    for (const s of [...sources].reverse()) {
      const n = Math.min(over, s.count());
      if (n > 0) s.closeTo(s.count() - n);
      over -= n;
    }
  };

  win.addEventListener("popstate", (e) => {
    const had = entries.get(id());
    if (!had) return;
    const now = win.history.state?.step || 0;
    if (now >= had) return; // forward, or back from another page
    e.stopImmediatePropagation();
    entries.set(id(), now);
    const next = then;
    then = null;
    const closes = open() > now;
    if (closes) closeDownTo(now);
    if (next) next();
    // What this entry stood for is closed already (another page of the bar was chosen): go on to what Back means here.
    else if (!closes) win.history.go(-1);
  }, true);

  return {
    /** A page is on screen: its steps count. Returns what to call when it no longer is. */
    add(source: Source) {
      sources.push(source);
      return () => { sources.splice(sources.indexOf(source), 1); };
    },
    /** Something opened: give it its entry. */
    sync() {
      const page = id();
      if (!page) return;
      for (let n = (entries.get(page) || 0) + 1; n <= open(); n += 1) {
        win.history.pushState({ ...win.history.state, step: n }, "", win.location.href);
        entries.set(page, n);
      }
    },
    /** Close down to `keep` steps, then do something (such as leaving the page). */
    back(keep: number, after?: () => void) {
      const had = entries.get(id()) || 0;
      if (had > keep) {
        then = after || (() => undefined);
        win.history.go(keep - had);
        return;
      }
      closeDownTo(keep);
      after?.();
    },
  };
}
