"use client";

import { useEffect, useRef } from "react";

/** Run `fn` every `ms` while the tab is visible (Batch 13.5). Nothing runs in a hidden tab. */
export function useEvery(fn: () => void, ms = 30_000) {
  const latest = useRef(fn);
  useEffect(() => {
    latest.current = fn;
  });
  useEffect(() => {
    const tick = window.setInterval(() => {
      if (document.visibilityState === "visible") latest.current();
    }, ms);
    return () => window.clearInterval(tick);
  }, [ms]);
}
