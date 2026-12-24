"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import {
  captionPlace, hasRoom, keyAction, nextShowable, progressLabel, roomForCaption, samePage, spotlightBox, type Box, type TourStep,
} from "@/lib/tour/engine";
import { closeFrontDialog, dialogCount, findPart, onScreen, unfoldMenuFor } from "@/lib/tour/find";

type Start = (steps: TourStep[], options?: { returnTo?: string }) => void;
type TourApi = { start: Start; stop: () => void; running: boolean };
const TourContext = createContext<TourApi>({ start: () => undefined, stop: () => undefined, running: false });
export const useTour = () => useContext(TourContext);

const WAIT_MS = 2600;
/** A button to press may be on a page that is still loading, and nothing after it works without it. */
const PRESS_WAIT_MS = 5000;
const PAGE_WAIT_MS = 8000;
const POLL_MS = 50;
/** A part is still once it hasn't moved for this many looks. */
const STILL_LOOKS = 3;
const FOLLOW_MS = 120;
const SLOW_MS = 900;
const CARD_WIDTH = 320;
const EDGE = 12;
const NOT_HERE = "This isn't here right now, so the guide stops.";

const screenSize = () => ({ width: window.innerWidth, height: window.innerHeight });

function boxOf(el: HTMLElement): Box {
  const r = el.getBoundingClientRect();
  return { top: r.top, left: r.left, width: r.width, height: r.height };
}

const near = (a: Box | null, b: Box | null) =>
  Boolean(a && b) && (["top", "left", "width", "height"] as const).every((k) => Math.abs((a as Box)[k] - (b as Box)[k]) < 0.75);

/** Bring a part to the middle of the screen at once, but leave it alone when it can already be seen in full. */
function bringIntoView(el: HTMLElement) {
  const r = el.getBoundingClientRect();
  const middle = document.elementFromPoint(Math.min(window.innerWidth - 1, Math.max(0, r.left + r.width / 2)), Math.min(window.innerHeight - 1, Math.max(0, r.top + Math.min(r.height / 2, 40))));
  const covered = middle && !middle.closest(".tour-root") && !el.contains(middle) && !middle.contains(el);
  const acrossOk = r.width >= window.innerWidth - EDGE * 2 || (r.left >= 0 && r.right <= window.innerWidth);
  if (acrossOk && r.top >= EDGE && r.bottom <= window.innerHeight - EDGE && !covered) return;
  el.scrollIntoView({ block: r.height > window.innerHeight * 0.6 ? "start" : "center", inline: acrossOk ? "nearest" : "center", behavior: "auto" });
}

/** On a very short screen the caption may fit neither above nor below: move the part up, or else down, until it does. */
function makeRoom(el: HTMLElement, card: { width: number; height: number }) {
  for (const block of ["start", "end"] as const) {
    if (hasRoom(spotlightBox(boxOf(el), screenSize()), card, screenSize())) return;
    el.scrollIntoView({ block, inline: "nearest", behavior: "auto" });
  }
}

type Shown = { index: number; spot: Box | null; ended?: string };
type Opened = { href: string; dialogs: number };

/**
 * Runs a tour over the real pages. The page behind stays live to look at but cannot be touched: a full-screen
 * shield takes every tap and click, and the page is made inert so keys can't reach it either. A step marked
 * `press` presses its part when the person goes on (Next, or a click on the lit part), so the real page or form
 * opens. Nothing is lit until its part has stopped moving, so the light never slides about.
 */
export function TourProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [steps, setSteps] = useState<TourStep[] | null>(null);
  const [index, setIndex] = useState(0);
  const [shown, setShown] = useState<Shown | null>(null);
  const [slow, setSlow] = useState(false);
  const [returns, setReturns] = useState(false);
  const [card, setCard] = useState({ width: CARD_WIDTH, height: 170 });
  const [skipped, setSkipped] = useState<boolean[]>([]);
  const cardSize = useRef(card);
  useEffect(() => {
    cardSize.current = card;
  }, [card]);
  const dir = useRef<1 | -1>(1);
  const showable = useRef<boolean[]>([]);
  const part = useRef<HTMLElement | null>(null);
  const before = useRef<Record<number, Opened>>({});
  const startedWith = useRef(0);
  const returnTo = useRef<string | undefined>(undefined);
  const cardRef = useRef<HTMLDivElement | null>(null);
  const nextRef = useRef<HTMLButtonElement | null>(null);
  const opener = useRef<HTMLElement | null>(null);
  const pathRef = useRef(pathname);
  useEffect(() => {
    pathRef.current = pathname;
  }, [pathname]);

  const clear = useCallback(() => {
    setSteps(null);
    setShown(null);
    setSkipped([]);
    showable.current = [];
    before.current = {};
  }, []);

  /** End it and put things back: close what it opened, and return to the Tutorial page if it began there. */
  const stop = useCallback(() => {
    for (let i = 0; i < 3 && dialogCount() > startedWith.current; i++) if (!closeFrontDialog()) break;
    const back = returnTo.current;
    clear();
    if (back) router.push(back);
    else window.setTimeout(() => opener.current?.focus?.(), 0);
  }, [clear, router]);

  /** End it and leave the person where it finished, ready to carry on. */
  const stay = useCallback(() => {
    const el = part.current;
    clear();
    window.setTimeout(() => {
      const control = el?.matches("button, a, input, select, textarea") ? el : el?.querySelector<HTMLElement>("input, select, textarea, button, a");
      control?.focus();
    }, 0);
  }, [clear]);

  const start = useCallback<Start>((next, options) => {
    if (next.length === 0) return;
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    returnTo.current = options?.returnTo;
    setReturns(Boolean(options?.returnTo));
    startedWith.current = dialogCount();
    showable.current = next.map(() => true);
    before.current = {};
    dir.current = 1;
    setSkipped([]);
    setShown(null);
    setIndex(0);
    setSteps(next);
  }, []);

  const running = steps !== null;
  const step = steps?.[index];
  const ready = shown !== null && shown.index === index;

  // The rest of the page cannot be reached while a tour runs: no taps (the shield), no keys (inert).
  useEffect(() => {
    if (!running) return;
    const shell = document.querySelector<HTMLElement>(".shell");
    shell?.setAttribute("inert", "");
    return () => shell?.removeAttribute("inert");
  }, [running]);

  // Open the page a step belongs on, wait for its part to be there and still, and skip it if it never is.
  useEffect(() => {
    if (!steps || !step) return;
    if (step.route && !samePage(pathRef.current, step.route)) router.push(step.route);
    if (step.target) unfoldMenuFor(step.target);
    const began = Date.now();
    let arrivedAt: number | null = null;
    let last: Box | null = null;
    let looks = 0;
    let seen: HTMLElement | null = null;
    let roomed: HTMLElement | null = null;
    const show = (next: Shown) => {
      window.clearInterval(timer);
      setSlow(false);
      setShown(next);
    };
    const missing = () => {
      if (step.press || step.none) {
        part.current = null;
        show({ index, spot: null, ended: step.none || NOT_HERE });
        return;
      }
      window.clearInterval(timer);
      showable.current[index] = false;
      setSkipped(showable.current.map((on) => !on));
      const to = nextShowable(index, dir.current, showable.current) ?? nextShowable(index, dir.current === 1 ? -1 : 1, showable.current);
      if (to === null) stop();
      else {
        if (to < index) dir.current = -1;
        setIndex(to);
      }
    };
    const timer = window.setInterval(() => {
      const onPage = !step.route || samePage(pathRef.current, step.route);
      if (Date.now() - began > SLOW_MS) setSlow(true);
      if (!onPage && Date.now() - began < PAGE_WAIT_MS) return;
      if (!step.target) return show({ index, spot: null });
      arrivedAt ??= Date.now();
      const el = findPart(step.target);
      if (!el) {
        last = null;
        looks = 0;
        if (Date.now() - arrivedAt > (step.wait ?? (step.press ? PRESS_WAIT_MS : WAIT_MS))) missing();
        return;
      }
      if (el !== seen) {
        seen = el;
        bringIntoView(el);
        last = null;
        looks = 0;
      }
      const box = boxOf(el);
      looks = near(last, box) ? looks + 1 : 0;
      last = box;
      if (looks < STILL_LOOKS) return;
      bringIntoView(el);
      if (el !== roomed) {
        roomed = el;
        makeRoom(el, cardSize.current);
      }
      if (!near(box, boxOf(el))) return;
      part.current = el;
      show({ index, spot: spotlightBox(box, screenSize()) });
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [steps, step, index, router, stop]);

  // Late-loading content or a resize can still move the part: follow it exactly, without sliding.
  useEffect(() => {
    if (!ready || !step?.target || shown?.ended) return;
    const target = step.target;
    const follow = () => {
      const el = part.current?.isConnected && onScreen(part.current) ? part.current : findPart(target);
      if (!el) return;
      part.current = el;
      const at = el.getBoundingClientRect();
      if (at.bottom < EDGE * 2 || at.top > window.innerHeight - EDGE * 2) bringIntoView(el); // pushed off by late content
      const next = spotlightBox(boxOf(el), screenSize());
      setShown((now) => (now && !near(now.spot, next) ? { ...now, spot: next } : now));
    };
    const timer = window.setInterval(follow, FOLLOW_MS);
    const resized = () => {
      follow();
      if (part.current) makeRoom(part.current, cardSize.current);
    };
    window.addEventListener("resize", resized);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("resize", resized);
    };
  }, [ready, step, shown?.ended]);

  useLayoutEffect(() => {
    if (!ready || !cardRef.current) return;
    const { offsetWidth: width, offsetHeight: height } = cardRef.current;
    setCard((now) => (now.width === width && now.height === height ? now : { width, height }));
  }, [ready, index]);

  const go = useCallback((to: 1 | -1) => {
    if (!steps || !step || !ready) return; // one press at a time
    dir.current = to;
    if (to === 1 && step.press && !shown?.ended) {
      before.current[index] = { href: window.location.href, dialogs: dialogCount() };
      part.current?.click();
    }
    const next = nextShowable(index, to, showable.current);
    if (next === null || (to === 1 && shown?.ended)) {
      if (to === 1) stop();
      return;
    }
    if (to === -1) {
      // Undo what the earlier step opened.
      const was = before.current[next];
      if (was) {
        for (let i = 0; i < 3 && dialogCount() > was.dialogs; i++) if (!closeFrontDialog()) break;
        if (was.href !== window.location.href) router.push(was.href.slice(window.location.origin.length));
      }
    }
    setIndex(next);
  }, [steps, step, ready, shown, index, stop, router]);

  // Arrow keys, Escape, and Tab kept inside the caption. The browser's own Back button also leaves the tour.
  useEffect(() => {
    if (!running) return;
    function onKey(event: KeyboardEvent) {
      const action = keyAction(event.key);
      if (action) {
        event.preventDefault();
        event.stopPropagation();
        if (event.repeat) return;
        if (action === "exit") stop();
        else go(action === "next" ? 1 : -1);
        return;
      }
      if (event.key === "Tab" && cardRef.current) {
        const items = Array.from(cardRef.current.querySelectorAll<HTMLElement>("button:not([disabled])"));
        if (items.length === 0) return;
        event.stopPropagation(); // a dialog behind keeps its own Tab trap
        const at = items.indexOf(document.activeElement as HTMLElement);
        event.preventDefault();
        items[(at + (event.shiftKey ? -1 : 1) + items.length) % items.length].focus();
      }
    }
    const onPop = () => clear();
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("popstate", onPop);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      window.removeEventListener("popstate", onPop);
    };
  }, [running, go, stop, clear]);

  useEffect(() => {
    if (ready) nextRef.current?.focus({ preventScroll: true });
  }, [ready, index]);

  const api = useMemo<TourApi>(() => ({ start, stop, running }), [start, stop, running]);
  const on = steps ? steps.map((_, i) => !skipped[i]) : [];
  const position = Math.max(1, on.slice(0, index + 1).filter(Boolean).length);
  const count = Math.max(1, on.filter(Boolean).length);
  const last = Boolean(shown?.ended) || (steps ? nextShowable(index, 1, on) === null : false);
  const first = steps ? nextShowable(index, -1, on) === null : true;
  const size = running && typeof window !== "undefined" ? screenSize() : { width: 1280, height: 800 };
  const spot = ready && shown?.spot ? roomForCaption(shown.spot, card, size) : null;
  const place = captionPlace(spot, card, size, 14, EDGE);
  const canStay = last && !shown?.ended && returns && Boolean(step?.target?.startsWith("tap:"));

  return (
    <TourContext.Provider value={api}>
      {children}
      {steps && step && typeof document !== "undefined"
        ? createPortal(
            <div className="tour-root" data-ready={ready ? "true" : "false"}>
              <div className="tour-shield" aria-hidden="true" onPointerDown={(e) => e.preventDefault()} />
              {!ready ? (
                slow ? <div className="tour-wait" role="status">One moment…</div> : <span className="sr-only" role="status">Loading step {index + 1} of {steps.length}</span>
              ) : (
                <>
                  {spot ? (
                    <div key={`s${index}`} className={step.press ? "tour-spot press" : "tour-spot"} aria-hidden="true"
                      onClick={step.press ? () => go(1) : undefined}
                      style={{ top: spot.top, left: spot.left, width: spot.width, height: spot.height }} />
                  ) : (
                    <div className="tour-dim" aria-hidden="true" />
                  )}
                  <div
                    key={`c${index}`}
                    ref={cardRef}
                    className="tour-card"
                    role="dialog"
                    aria-modal="true"
                    aria-label="Tutorial"
                    style={{ top: place.top, left: place.left, width: `min(${CARD_WIDTH}px, calc(100vw - ${EDGE * 2}px))` }}
                  >
                    <div className="tour-foot">
                      <span className="tour-bar" aria-hidden="true"><span style={{ width: `${(position / count) * 100}%` }} /></span>
                      <span className="tour-count" aria-label={`Step ${progressLabel(position, count)}`}>{progressLabel(position, count)}</span>
                    </div>
                    <p className="tour-text" role="status" aria-live="polite">{shown?.ended || step.text}</p>
                    <div className="tour-actions">
                      {last ? null : <button type="button" className="tour-skip" onClick={stop}>Skip</button>}
                      {canStay ? <button type="button" className="tour-btn tour-stay" onClick={stay}>Do it now</button> : null}
                      <button type="button" className="tour-btn" onClick={() => go(-1)} disabled={first}>Back</button>
                      <button type="button" className="tour-btn primary" ref={nextRef} onClick={() => (last ? stop() : go(1))}>{last ? "Done" : "Next"}</button>
                    </div>
                  </div>
                </>
              )}
            </div>,
            document.body,
          )
        : null}
    </TourContext.Provider>
  );
}
