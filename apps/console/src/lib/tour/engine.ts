/**
 * The tutorial's pure logic: which steps run, how the spotlight and caption sit on the screen, and which
 * areas a person is offered. No React and no page knowledge, so the same engine can be reused (FamilyOS) and
 * is easy to test. The steps themselves live in ./steps.ts.
 */

export type TourStep = {
  /** The page this step belongs on. The tour opens it when the person isn't there. */
  route?: string;
  /** The one part to light up (see ./find.ts for how it is named). None: the caption sits in the middle. */
  target?: string;
  /** One short line, 15 words at most. */
  text: string;
  /** How long to wait for the part to show up before skipping the step (milliseconds). */
  wait?: number;
  /** Going on presses this part for the person, so the next screen or form really opens. Never one that saves. */
  press?: boolean;
  /** Said, and the guide ends here, when a part to press isn't there. */
  none?: string;
};

/** How to do one thing, button by button. */
export type Guide = { id: string; title: string; words?: string; steps: TourStep[] };

export type Box = { top: number; left: number; width: number; height: number };
export type Size = { width: number; height: number };

export const CAPTION_WORDS_MAX = 15;

export function wordCount(text: string): number {
  return text.trim().split(/\s+/).filter(Boolean).length;
}

/** What the person is allowed to open, from the one rule the console navigation already uses. */
export function visibleAreas<T extends { operatorOnly?: boolean; holderOnly?: boolean }>(
  items: readonly T[],
  who: { isOperator: boolean; isHolder: boolean },
): T[] {
  return items.filter((item) => (!item.operatorOnly || who.isOperator) && (!item.holderOnly || who.isHolder));
}

/** The next step to try after `from`, going `dir` (1 forward, -1 back), or null at either end. */
export function stepAfter(from: number, dir: 1 | -1, total: number): number | null {
  const next = from + dir;
  return next >= 0 && next < total ? next : null;
}

/**
 * Where to go once step `from` has turned out to have nothing to show (its target isn't on the screen). Keeps
 * heading the way the person was going; at the end of that road it turns round so the tour never gets stuck,
 * and returns null only when no step at all can be shown.
 */
export function nextShowable(from: number, dir: 1 | -1, shown: readonly boolean[]): number | null {
  for (let i = from + dir; i >= 0 && i < shown.length; i += dir) if (shown[i]) return i;
  return null;
}

/** Same page, ignoring the part after "?" and "#" and a trailing slash. */
export function samePage(current: string, wanted: string): boolean {
  const clean = (value: string) => value.split(/[?#]/)[0].replace(/\/+$/, "") || "/";
  return clean(current) === clean(wanted);
}

/** The lit-up box: the target grown a little, kept inside the screen. */
export function spotlightBox(target: Box, viewport: Size, pad = 8): Box {
  const top = Math.max(0, target.top - pad);
  const left = Math.max(0, target.left - pad);
  const right = Math.min(viewport.width, target.left + target.width + pad);
  const bottom = Math.min(viewport.height, target.top + target.height + pad);
  return { top, left, width: Math.max(0, right - left), height: Math.max(0, bottom - top) };
}

/** Room to the right or left of the part, for a screen too short for above or below (a phone on its side). */
function besideOf(spot: Box, card: Size, viewport: Size, gap: number, edge: number): number | null {
  const right = spot.left + spot.width + gap;
  if (right + card.width + edge <= viewport.width) return right;
  const left = spot.left - gap - card.width;
  return left >= edge ? left : null;
}

/** Whether the caption fits above, below or beside the part without cutting the part short. */
export function hasRoom(spot: Box, card: Size, viewport: Size, gap = 14, edge = 12): boolean {
  const need = card.height + gap + edge;
  return spot.top + spot.height + need <= viewport.height || spot.top >= need || besideOf(spot, card, viewport, gap, edge) !== null;
}

/**
 * What can be lit so the caption still fits beside it: a part taller than the room left is lit at its top, so
 * the caption never covers what it is teaching.
 */
export function roomForCaption(spot: Box, card: Size, viewport: Size, gap = 14, edge = 12): Box {
  const need = card.height + gap + edge;
  if (hasRoom(spot, card, viewport, gap, edge)) return spot;
  return { ...spot, height: Math.max(40, viewport.height - need - spot.top) };
}

/** Guides matching what someone typed: every word must appear in the title, its other words, or the area's name. */
export function searchGuides<A extends { label: string; guides: readonly Guide[] }>(areas: readonly A[], query: string): { area: A; guide: Guide }[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length === 0) return [];
  return areas.flatMap((area) => area.guides
    .filter((guide) => {
      const text = `${guide.title} ${guide.words || ""} ${area.label}`.toLowerCase();
      return words.every((word) => text.includes(word));
    })
    .map((guide) => ({ area, guide })));
}

/**
 * Where the caption card goes: under the lit-up part when there is room, otherwise above it, otherwise
 * pinned to the bottom edge. Always fully on the screen. With no target it is centred.
 */
export function captionPlace(spot: Box | null, card: Size, viewport: Size, gap = 14, edge = 12): { top: number; left: number } {
  const maxLeft = Math.max(edge, viewport.width - card.width - edge);
  if (!spot) {
    return { top: Math.max(edge, (viewport.height - card.height) / 2), left: Math.min(maxLeft, Math.max(edge, (viewport.width - card.width) / 2)) };
  }
  const left = Math.min(maxLeft, Math.max(edge, spot.left + spot.width / 2 - card.width / 2));
  const below = spot.top + spot.height + gap;
  if (below + card.height + edge <= viewport.height) return { top: below, left };
  const above = spot.top - gap - card.height;
  if (above >= edge && above + card.height + edge <= viewport.height) return { top: above, left };
  const beside = besideOf(spot, card, viewport, gap, edge);
  if (beside !== null) return { top: Math.min(Math.max(edge, spot.top), Math.max(edge, viewport.height - card.height - edge)), left: beside };
  return { top: Math.max(edge, viewport.height - card.height - edge), left };
}

/** "3 of 8" for the progress count. */
export function progressLabel(position: number, total: number): string {
  return `${position} of ${total}`;
}

export type TourKey = "next" | "back" | "exit" | null;

/** What a key press means inside the tour. */
export function keyAction(key: string): TourKey {
  if (key === "ArrowRight" || key === "ArrowDown") return "next";
  if (key === "ArrowLeft" || key === "ArrowUp") return "back";
  if (key === "Escape") return "exit";
  return null;
}

const OFFER_PREFIX = "fos.tour.offered.";

/** The storage key that remembers the first-sign-in offer was shown to this account on this device. */
export function offerKey(username: string): string {
  return `${OFFER_PREFIX}${username.trim().toLowerCase()}`;
}
