/**
 * Where a link or a notice was going when the app turned out to be locked. After unlocking, the person lands there
 * instead of on Home. Kept in memory only, and forgotten on sign-out so nobody lands on someone else's screen.
 * The family app and Family Circle have the same file.
 */

/** Screens that are part of getting in, or that need what was on screen before them. */
const NOT_KEPT = new Set(["", "index", "unlock", "join", "my-details", "two-step", "compose", "viewer", "home"]);
const KEPT_FOR_MS = 15 * 60 * 1000;

type Params = Record<string, string | string[] | undefined>;
let kept: { place: string; at: number } | null = null;

/** The screen as a link: its path, with the parameters that aren't already part of the path. */
export function placeFrom(path: string, segments: readonly string[], params: Params): string | null {
  const first = path.split("/").filter(Boolean)[0] || "";
  if (NOT_KEPT.has(first)) return null;
  const inPath = new Set(segments.filter((s) => /^\[.+\]$/.test(s)).map((s) => s.replace(/^\[(\.\.\.)?|\]$/g, "")));
  const query = Object.entries(params)
    .filter(([name, value]) => !inPath.has(name) && typeof value === "string" && value !== "")
    .map(([name, value]) => `${encodeURIComponent(name)}=${encodeURIComponent(value as string)}`)
    .join("&");
  return query ? `${path}?${query}` : path;
}

export function keepPlace(place: string | null, now = Date.now()): void {
  if (place) kept = { place, at: now };
}

/** The place kept, once. */
export function takePlace(now = Date.now()): string | null {
  const was = kept;
  kept = null;
  return was && now - was.at < KEPT_FOR_MS ? was.place : null;
}

export function forgetPlace(): void {
  kept = null;
}
