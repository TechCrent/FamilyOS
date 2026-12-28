/**
 * What happens when a page that is already open further back is opened again. The navigator takes it out and puts it on
 * top, but Android (react-native-screens) marks a page taken out as leaving for good, so whatever it later stops
 * showing stays painted over the new. So: the bottom page is gone back to, and any other is opened as a new copy.
 */
type Page = { key: string; name: string };
type Pages<R extends Page> = { index: number; routes: R[] };

export function withoutMovedPages<R extends Page, S extends Pages<R>>(before: Pages<R>, after: S, newKey: (name: string) => string): S {
  const top = after.routes[after.routes.length - 1];
  const was = before.routes.findIndex((r) => r.key === top?.key);
  if (was < 0 || was === after.routes.length - 1) return after;
  if (was === 0) return { ...after, index: 0, routes: [top] };
  return { ...after, routes: [...after.routes.slice(0, -1), { ...top, key: newKey(top.name) }] };
}
