"use client";

/**
 * One "amounts shown" switch for every money page: pressing any eye shows the amounts
 * on all of them, and it stays on while moving between them. It lives in memory only, never in storage, so a
 * reload, a lock or a sign-out always starts hidden. `useAmountsGuard` (mounted once, in the shell) hides it again.
 */
import { useEffect, useSyncExternalStore } from "react";
import { blurHides, hidesLater, isMoneyPath } from "./moneyPages";

let shown = false;
const listeners = new Set<() => void>();

export function setAmountsShown(next: boolean) {
  if (next === shown) return;
  shown = next;
  listeners.forEach((l) => l());
}
export const hideAmountsNow = () => setAmountsShown(false);
/** The switch as it is now, for plain functions that format an amount. A component using it must also call `useAmountsShown` so it draws again when the eye is pressed. */
export const amountsAreShown = () => shown;

const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };

/** Same shape as `useState(false)`, so a page swaps one line. */
export function useAmountsShown(): [boolean, (next: boolean | ((was: boolean) => boolean)) => void] {
  const now = useSyncExternalStore(subscribe, () => shown, () => false);
  return [now, (next) => setAmountsShown(typeof next === "function" ? next(shown) : next)];
}

/** Hides the amounts when the path leaves the money pages, the tab is hidden, the window loses focus to another program, or the page goes away. */
export function useAmountsGuard(pathname: string | null) {
  useEffect(() => { if (!isMoneyPath(pathname)) hideAmountsNow(); }, [pathname]);
  useEffect(() => {
    const onHidden = () => { if (document.visibilityState === "hidden") hideAmountsNow(); };
    let watch: ReturnType<typeof setInterval> | undefined;
    const onFocus = () => clearInterval(watch);
    const onBlur = () => {
      if (blurHides(document.activeElement as HTMLInputElement | null)) return hideAmountsNow();
      // In a frame or a picker of ours: the browser says nothing more when the person then goes to another program, so look.
      const since = Date.now();
      const inFrame = document.activeElement?.tagName === "IFRAME";
      clearInterval(watch);
      watch = setInterval(() => {
        if (!shown) return clearInterval(watch);
        if (hidesLater({ inFrame, windowFocused: document.hasFocus(), awayMs: Date.now() - since })) { clearInterval(watch); hideAmountsNow(); }
      }, 2000);
    };
    document.addEventListener("visibilitychange", onHidden);
    window.addEventListener("blur", onBlur);
    window.addEventListener("focus", onFocus);
    window.addEventListener("pagehide", hideAmountsNow);
    return () => {
      document.removeEventListener("visibilitychange", onHidden);
      window.removeEventListener("blur", onBlur);
      window.removeEventListener("focus", onFocus);
      clearInterval(watch);
      window.removeEventListener("pagehide", hideAmountsNow);
    };
  }, []);
}
