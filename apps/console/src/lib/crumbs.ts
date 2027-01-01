/**
 * The trail shown at the very top of a page ("Business › Corner Hardware › People › Esi Owusu"). Pure helpers, so
 * they can be tested without React. Every level says how to leave it (`close` = go up to the level above).
 */
export type Crumb = { key: string; level: number; label: string; close: () => void };
export type TrailItem = { label: string; /** null for the last item: the place you are in. */ go: (() => void) | null };

/** Same level twice (two views registered at once): the one registered last wins. Sorted from the outside in. */
export function orderedCrumbs(crumbs: readonly Crumb[]): Crumb[] {
  const byLevel = new Map<number, Crumb>();
  for (const c of crumbs) if (c.label.trim()) byLevel.set(c.level, c);
  return [...byLevel.values()].sort((a, b) => a.level - b.level);
}

/** The page's own name first, then each open level. Nothing (no trail) while only the page itself is open. */
export function buildTrail(pageLabel: string | null, crumbs: readonly Crumb[]): TrailItem[] {
  const levels = orderedCrumbs(crumbs);
  if (levels.length === 0) return [];
  const items: TrailItem[] = [];
  if (pageLabel) items.push({ label: pageLabel, go: levels[0].close });
  levels.forEach((c, i) => items.push({ label: c.label.trim(), go: levels[i + 1]?.close ?? null }));
  return items.length > 1 ? items : [];
}

/** The nav label of the page for a path: the longest matching href wins, so /finance beats /. */
export function pageLabelFor(pathname: string, pages: readonly { href: string; label: string }[]): string | null {
  let best: { href: string; label: string } | null = null;
  for (const p of pages) {
    const hit = pathname === p.href || pathname.startsWith(`${p.href}/`);
    if (hit && (!best || p.href.length > best.href.length)) best = p;
  }
  return best ? best.label : null;
}

/** Drops the listed query parameters (the inner levels) from a query string, keeping the rest. */
export function withoutParams(query: string, names: readonly string[]): string {
  const next = new URLSearchParams(query);
  for (const n of names) next.delete(n);
  return next.toString();
}

/**
 * Where each kind of level sits in the trail, from the outside in: the record, its tab, then what opens inside the tab
 * (a worker, an item, a building project) and what opens inside that (a stage).
 */
export const CRUMB_LEVEL = { record: 1, tab: 2, inner: 3, deeper: 4 } as const;

/** The query parameters that hold the levels inside a tab. Leaving the record or changing the tab clears them. */
export const INNER_PARAMS = ["worker", "item", "sale", "part", "project", "stage", "group", "run", "stay", "investment"] as const;
