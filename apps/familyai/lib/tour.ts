/**
 * Tutorials: the plain logic behind the spotlight tour (an identical copy lives in both apps; the
 * steps themselves are in tourSteps.ts, one file per app). Nothing here touches the screen, so it can be tested.
 */

/** One part of a screen to point at. */
export type TourStep = {
  /** The id a screen gave to the part (see TourTarget). */
  target: string;
  /** A short caption, about fifteen words at most. */
  text: string;
  /** The screen it is on (a path such as "/more"); the tour goes there first when it is somewhere else. */
  go?: string;
  /** Only for people who have this (see buildCan). Left out: everyone. */
  needs?: string;
  /** Next presses this part, to open what comes after. Never on anything that saves, sends, pays or deletes. */
  press?: boolean;
  /** What to say when a part to press isn't there yet (an empty list). The guide ends on it. */
  none?: string;
  /** With `press`: a menu some screens skip. When it isn't there the guide simply goes on. */
  maybe?: boolean;
};

/** How to do one thing: "Add a person". Each step says exactly what to press or fill in. */
export type Guide = {
  id: string;
  title: string;
  /** Other words people may search for. */
  words?: string;
  needs?: string;
  steps: TourStep[];
};

/** One area and the things you can do there. `I` is the app's own icon type. */
export type Tour<I = unknown> = {
  id: string;
  label: string;
  meta: string;
  icon: I;
  /** Only for people who have this. Left out: everyone. */
  needs?: string;
  guides: Guide[];
};

/** What this person may open, as a set of words ("adult", "officer" and the permission codes the server gave). */
export function buildCan(me: { permissions?: string[]; adult?: boolean } | null | undefined, officerCodes: readonly string[] = []): Set<string> {
  const can = new Set<string>(me?.permissions || []);
  if (me?.adult) can.add("adult");
  if ((me?.permissions || []).some((code) => officerCodes.includes(code))) can.add("officer");
  return can;
}

/**
 * Does this person have what `needs` asks for? "adult", "officer" or a permission code; "perm:d05." means any
 * permission code starting so; "a|b" means either. Nothing asked: everyone.
 */
export function allowed(needs: string | undefined, can: ReadonlySet<string>): boolean {
  if (!needs) return true;
  return needs.split("|").some((one) => {
    if (!one.startsWith("perm:")) return can.has(one);
    const prefix = one.slice(5);
    for (const code of can) if (code.startsWith(prefix)) return true;
    return false;
  });
}

/** The steps this person can be shown (a step for something they may not have is never listed). */
export function usableSteps(steps: readonly TourStep[], can: ReadonlySet<string>): TourStep[] {
  return steps.filter((step) => allowed(step.needs, can));
}

/** The areas to list, each with only the guides this person can use. */
export function visibleTours<I>(tours: readonly Tour<I>[], can: ReadonlySet<string>): Tour<I>[] {
  return tours
    .filter((tour) => allowed(tour.needs, can))
    .map((tour) => ({ ...tour, guides: tour.guides.filter((g) => allowed(g.needs, can) && usableSteps(g.steps, can).length > 0) }))
    .filter((tour) => tour.guides.length > 0);
}

/** Guides matching what someone typed: every word must be in the title, the area's name or the extra words. */
export function searchGuides<I>(tours: readonly Tour<I>[], query: string): { tour: Tour<I>; guide: Guide }[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  return tours.flatMap((tour) => tour.guides
    .filter((guide) => {
      const text = `${guide.title} ${tour.label} ${guide.words || ""}`.toLowerCase();
      return words.every((w) => text.includes(w));
    })
    .map((guide) => ({ tour, guide })));
}

// ---------------------------------------------------------------- finding a step

/**
 * Walks from `from` in a direction to the first step that can really be shown, marking the ones that
 * can't (nothing on the screen for it: an empty list, no right) as skipped. Returns null at the end.
 */
export async function findStep<T>(
  steps: readonly TourStep[],
  from: number,
  direction: 1 | -1,
  locate: (step: TourStep, index: number) => Promise<T | null>,
  skipped: Set<number>,
): Promise<{ index: number; found: T } | null> {
  for (let i = from; i >= 0 && i < steps.length; i += direction) {
    if (skipped.has(i)) continue;
    const found = await locate(steps[i], i);
    if (found) return { index: i, found };
    skipped.add(i);
  }
  return null;
}

/** "2 of 5": steps shown so far (this one included) against all that remain possible. */
export function progressOf(index: number, total: number, skipped: ReadonlySet<number>): { at: number; of: number } {
  let before = 0;
  for (let i = 0; i < index; i++) if (!skipped.has(i)) before++;
  return { at: before + 1, of: Math.max(before + 1, total - skipped.size) };
}

// ---------------------------------------------------------------- the registry of parts

export type Rect = { x: number; y: number; width: number; height: number };
export type Measurable = { measureInWindow: (done: (x: number, y: number, width: number, height: number) => void) => void };
type Entry = { node: Measurable; focused: () => boolean; at: number; layer: number; press?: () => void };

const targets = new Map<string, Entry[]>();
let counter = 0;

/** A screen's part makes itself findable. `focused` says whether its screen is the one in front. */
export function registerTarget(id: string, node: Measurable, focused: () => boolean = () => true, press?: () => void, layer = 0): () => void {
  const entry: Entry = { node, focused, at: ++counter, layer, press };
  targets.set(id, [...(targets.get(id) || []), entry]);
  return () => {
    const rest = (targets.get(id) || []).filter((e) => e !== entry);
    if (rest.length) targets.set(id, rest);
    else targets.delete(id);
  };
}

// ---------------------------------------------------------------- pop-up sheets

type Layer = { id: number; close: () => void };
let layers: Layer[] = [];
const watchers = new Set<() => void>();

/** A sheet says it is open; it is taken off again when it closes. 0 is the screen itself. */
export function openLayer(layer: Layer): () => void {
  layers = [...layers, layer];
  watchers.forEach((w) => w());
  return () => {
    layers = layers.filter((l) => l !== layer);
    watchers.forEach((w) => w());
  };
}
export const topLayer = () => (layers.length ? layers[layers.length - 1].id : 0);
export const layerCount = () => layers.length;
export function closeTopLayer() {
  layers[layers.length - 1]?.close();
}
export function watchLayers(watcher: () => void): () => void {
  watchers.add(watcher);
  return () => { watchers.delete(watcher); };
}

/**
 * The parts a step's target names, on the screen or sheet in front. "a|b" is either one (the first that is there);
 * a name ending in * matches any that start so, for a label that changes ("tap:Notifications*").
 */
function entriesFor(target: string): Entry[] {
  const top = topLayer();
  for (const id of target.split("|")) {
    const found = id.endsWith("*")
      ? [...targets.entries()].filter(([key]) => key.startsWith(id.slice(0, -1))).flatMap(([, list]) => list)
      : targets.get(id) || [];
    const here = found.filter((e) => e.layer === top && e.focused());
    if (here.length) return here;
  }
  return [];
}

/** Every part with this id on the screen in front (a list's rows share one id). */
export function findTargets(id: string): Measurable[] {
  return entriesFor(id).map((e) => e.node);
}

/** What pressing this part does, if it can be pressed. */
export function pressOf(id: string, node: Measurable): (() => void) | undefined {
  return entriesFor(id).find((e) => e.node === node)?.press;
}

export function measure(node: Measurable): Promise<Rect | null> {
  return new Promise((resolve) => {
    try {
      node.measureInWindow((x, y, width, height) => {
        const ok = [x, y, width, height].every((n) => Number.isFinite(n)) && width > 0 && height > 0;
        resolve(ok ? { x, y, width, height } : null);
      });
    } catch {
      resolve(null);
    }
  });
}

/** Waits for a part to appear (a screen takes a moment to open); empty when none does within the time. */
export async function waitForTargets(id: string, timeoutMs: number, pollMs = 80): Promise<Measurable[]> {
  const end = Date.now() + timeoutMs;
  for (;;) {
    const found = findTargets(id);
    if (found.length) return found;
    if (Date.now() >= end) return [];
    await new Promise((r) => setTimeout(r, pollMs));
  }
}

/** Of several rects the one highest up on the screen (the first row of a list). */
export function topmost(rects: readonly Rect[]): Rect | null {
  let best: Rect | null = null;
  for (const r of rects) if (!best || r.y < best.y) best = r;
  return best;
}

/** Same page? ("/more?x=1" is "/more"; a trailing slash doesn't matter.) */
export function samePath(current: string | null | undefined, wanted: string): boolean {
  const clean = (p: string) => (p.split(/[?#]/)[0].replace(/\/+$/, "") || "/");
  return Boolean(current) && clean(current as string) === clean(wanted);
}

// ---------------------------------------------------------------- drawing

export const SPOT_PAD = 8;

/** The cut-out: the part grown by a margin, kept inside the window. */
export function spotlightRect(target: Rect, win: { width: number; height: number }, pad = SPOT_PAD): Rect {
  const x = Math.max(4, target.x - pad);
  const y = Math.max(4, target.y - pad);
  const right = Math.min(win.width - 4, target.x + target.width + pad);
  const bottom = Math.min(win.height - 4, target.y + target.height + pad);
  return { x, y, width: Math.max(0, right - x), height: Math.max(0, bottom - y) };
}

/** Is the part fully in view, with room for the caption not counted? */
export function inView(target: Rect, area: { top: number; bottom: number }): boolean {
  return target.y >= area.top && target.y + target.height <= area.bottom;
}

/** Can enough of the part be seen to teach it? A sliver at the edge can't. */
export function canSee(target: Rect, area: { top: number; bottom: number }): boolean {
  const seen = Math.min(target.y + target.height, area.bottom) - Math.max(target.y, area.top);
  return seen >= Math.min(24, target.height * 0.6);
}

/** A part too tall to leave room for the caption is lit from its top, as far as the caption allows. */
export function roomForCaption(spot: Rect, area: { top: number; bottom: number }, captionHeight: number, gap = 14): Rect {
  const y = Math.max(spot.y, area.top);
  const end = Math.min(spot.y + spot.height, area.bottom);
  const below = area.bottom - end >= captionHeight + gap;
  const above = y - area.top >= captionHeight + gap;
  const bottom = below || above ? end : Math.max(y + 40, area.bottom - captionHeight - gap);
  return { ...spot, y, height: Math.max(0, Math.min(end, bottom) - y) };
}

/** Where the caption goes: under the cut-out when it fits, otherwise above, otherwise at the top. */
export function captionPlacement(spot: Rect, area: { top: number; bottom: number }, captionHeight: number, gap = 14): { place: "below" | "above" | "top"; top: number } {
  const below = spot.y + spot.height + gap;
  if (below + captionHeight <= area.bottom) return { place: "below", top: below };
  const above = spot.y - gap - captionHeight;
  if (above >= area.top) return { place: "above", top: above };
  return { place: "top", top: Math.max(area.top, area.bottom - captionHeight) };
}

// ---------------------------------------------------------------- offering the tour

/** Screens where nothing may be put on top: first details, set-ups, the lock, sign-in. */
const NOT_NOW = new Set(["", "index", "unlock", "my-details", "two-step", "join", "tutorial"]);

/**
 * Offered once, at first sign-in on this phone and account: only when signed in, details already seen,
 * on the app's own Home with nothing else (a lock, a set-up, a link or a notice) in front, and not offered before.
 */
export function shouldOffer(state: { seen: boolean; signedIn: boolean; firstTime: boolean; firstSegment: string | undefined; path: string | undefined; homePath: string; running: boolean }): boolean {
  if (state.seen || !state.signedIn || state.firstTime || state.running) return false;
  if (NOT_NOW.has(state.firstSegment ?? "")) return false;
  return samePath(state.path, state.homePath);
}
