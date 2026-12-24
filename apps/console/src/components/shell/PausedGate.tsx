"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useSyncExternalStore } from "react";
import { Mark } from "@/components/brand/Mark";
import { API_BASE } from "@/lib/api";
import { isPaused, PAUSED_PAGE, PAUSED_POLL_MS, setPaused, showsPausedScreen, subscribePaused } from "@/lib/paused";

async function askServer(): Promise<boolean | null> {
  try {
    const response = await fetch(`${API_BASE}/ops/paused/`, { cache: "no-store", credentials: "same-origin" });
    if (!response.ok && response.status !== 503) return null;
    const body = (await response.json()) as { paused?: boolean };
    return typeof body.paused === "boolean" ? body.paused : null;
  } catch {
    return null; // Can't tell: keep whatever is showing.
  }
}

/**
 * Mounted once at the root. When the server is paused, hides everything behind one short Paused screen
 * (nobody is signed out, nothing is wiped), asks every 30 seconds and when the tab comes back, and
 * carries on by itself when the server says it is on again.
 */
export function PausedGate() {
  const pathname = usePathname();
  const paused = useSyncExternalStore(subscribePaused, isPaused, () => false);
  const shown = paused && showsPausedScreen(pathname);

  // One quiet look when the console opens, so a visit while paused doesn't wait for a failing call.
  useEffect(() => {
    let live = true;
    void askServer().then((answer) => {
      if (live && answer === true) setPaused(true);
    });
    return () => {
      live = false;
    };
  }, []);

  useEffect(() => {
    if (!paused) return;
    let live = true;
    async function check() {
      const answer = await askServer();
      if (!live || answer !== false) return;
      setPaused(false);
      // The pages behind kept their place; reload so they fetch again from a working server.
      window.location.reload();
    }
    const timer = window.setInterval(() => void check(), PAUSED_POLL_MS);
    const back = () => {
      if (document.visibilityState === "visible") void check();
    };
    document.addEventListener("visibilitychange", back);
    window.addEventListener("focus", back);
    return () => {
      live = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", back);
      window.removeEventListener("focus", back);
    };
  }, [paused]);

  useEffect(() => {
    if (shown) document.body.setAttribute("data-paused", "true");
    else document.body.removeAttribute("data-paused");
    return () => document.body.removeAttribute("data-paused");
  }, [shown]);

  if (!shown) return null;
  return (
    <div className="paused-root" role="status" aria-live="polite">
      <div className="paused-card">
        <span className="paused-mark" aria-hidden="true"><Mark size={40} /></span>
        <h1>Paused</h1>
        <p>This is switched off for now. Please try again later.</p>
        <Link href={PAUSED_PAGE} className="paused-link">Turn back on</Link>
      </div>
    </div>
  );
}
