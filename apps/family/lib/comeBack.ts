/**
 * Where a person was, or where a link or a notice was going, when the app locked or Android closed it. They land there
 * instead of on Home. Forgotten on sign-out so nobody lands on someone else's screen (kept on the phone by comeBackStore.ts).
 * The family app and Family Circle have the same file.
 */

/** Screens that are part of getting in, or that need what was on screen before them. */
const NOT_KEPT = new Set(["", "index", "unlock", "join", "my-details", "two-step", "compose", "viewer", "home"]);
/** Screens for getting in: passing through one doesn't change where the person was. */
const GETTING_IN = new Set(["", "index", "unlock", "join", "my-details", "two-step"]);
const KEPT_FOR_MS = 15 * 60 * 1000;
/** Words in a link rather than an address: never written to the phone. */
const WORDS = new Set(["draft", "title", "name", "q", "code", "handoff", "username", "filename"]);

type Params = Record<string, string | string[] | undefined>;
let kept: { place: string; at: number } | null = null;
/** The last page worth coming back to; under a photo picker or a viewer, the page it opened from. */
let here: string | null = null;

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

/** Called on each move through the app, with `placeFrom` of the new screen. Returns where to come back to. */
export function visit(path: string, place: string | null): string | null {
  const first = path.split("/").filter(Boolean)[0] || "";
  if (place) here = place;
  else if (first === "home") here = null;
  else if (GETTING_IN.has(first)) return null;
  return here;
}

/** They are in, on a page of their own: a place kept from before is no longer wanted. */
export function settled(): void {
  kept = null;
}

/** What to write down on leaving the app: the page's address, without any words it carries. */
export function leaving(now = Date.now()): string | null {
  const place = here ?? (kept && now - kept.at < KEPT_FOR_MS ? kept.place : null);
  if (!place) return null;
  const [path, query] = place.split("?");
  const left = (query || "").split("&").filter((pair) => pair && !WORDS.has(decodeURIComponent(pair.split("=")[0])));
  return left.length ? `${path}?${left.join("&")}` : path;
}

export type Written = { user: string; place: string; at: number };

/** The place written down, if it is this person's and recent enough. */
export function readWritten(raw: string | null, user: string, now = Date.now()): string | null {
  try {
    const was = JSON.parse(raw || "null") as Partial<Written> | null;
    if (!was || was.user !== user || typeof was.at !== "number" || typeof was.place !== "string") return null;
    const away = now - was.at;
    return was.place.startsWith("/") && away >= 0 && away < KEPT_FOR_MS ? was.place : null;
  } catch {
    return null;
  }
}

export function forgetPlace(): void {
  kept = null;
  here = null;
}
