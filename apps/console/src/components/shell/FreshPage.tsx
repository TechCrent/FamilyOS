"use client";

import { Fragment, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { RECORDS_CHANGED } from "@/lib/recordsChanged";

const HOLD_HEIGHT_MS = 1500;
const TYPED = "textarea, input:not([type=search]):not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit])";

/**
 * The page on screen, loaded again when FamilyAI changes something. The open record and tab are
 * in the address, so they stay. Words someone is still typing are never thrown away: they are asked first.
 */
export function FreshPage({ page, skip, top, children }: {
  page: string;
  /** The Ask page shows the chat itself, so it is left alone. */
  skip: boolean;
  /** Kept above the page and not loaded again with it (the "you are here" trail). */
  top?: ReactNode;
  children: ReactNode;
}) {
  const main = useRef<HTMLElement>(null);
  const typed = useRef(new Set<HTMLInputElement | HTMLTextAreaElement>());
  const [round, setRound] = useState(0);
  const [stale, setStale] = useState<string | null>(null); // the page that has something new; another page loads fresh

  const refresh = useCallback(() => {
    setStale(null);
    typed.current.clear();
    const el = main.current;
    if (el) {
      // The page keeps its height while it loads, so the place scrolled to is kept.
      el.style.minHeight = `${el.offsetHeight}px`;
      window.setTimeout(() => { el.style.minHeight = ""; }, HOLD_HEIGHT_MS);
    }
    setRound((n) => n + 1);
  }, []);

  useEffect(() => {
    if (skip) return;
    const changed = () => {
      const unfinished = [...typed.current].some((el) => el.isConnected && el.value.trim() !== "");
      if (unfinished || document.querySelector(".ui-dialog")) setStale(page);
      else refresh();
    };
    window.addEventListener(RECORDS_CHANGED, changed);
    return () => window.removeEventListener(RECORDS_CHANGED, changed);
  }, [page, skip, refresh]);

  return (
    <>
      <main ref={main} className="main" id="content" onInput={(e) => {
        const el = e.target as HTMLElement;
        if (el.matches(TYPED)) typed.current.add(el as HTMLInputElement);
      }}>
        {top}
        <Fragment key={round}>{children}</Fragment>
      </main>
      {stale === page && !skip ? (
        <div className="ui-toast" role="status">
          <p>This page has new information.</p>
          <button className="ui-btn secondary" type="button" onClick={refresh}>Refresh</button>
        </div>
      ) : null}
    </>
  );
}
