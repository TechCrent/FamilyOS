"use client";

import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Compass } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { offerKey, type TourStep } from "@/lib/tour/engine";
import { MENU_STEP, stepsForArea, TUTORIAL_ROUTE } from "@/lib/tour/steps";
import { useTour } from "./TourProvider";

const WELCOME = ["/command-centre", "/command-centre/tasks", "/command-centre/calendar", "/command-centre/messages"];

/** The short first look: the menu, the day-to-day pages, and where to find the full tutorial again. */
export function welcomeSteps(allowed: readonly string[]): TourStep[] {
  const areas = WELCOME.filter((href) => allowed.includes(href));
  return [
    MENU_STEP,
    // Just the page itself: a quick look stays quick. Each area's full tour is on the Tutorial page.
    ...areas.flatMap((href) => stepsForArea(href).slice(1, 2)),
    { target: `[data-tour="nav:${TUTORIAL_ROUTE}"], .phone-bar .phone-menu`, text: "Find the full tutorial here whenever you want it again.", wait: 300 },
  ];
}

/**
 * Offered once, the first time this account signs in on this device. Either answer is remembered, so it
 * never comes back on its own; the Tutorial page is always there.
 */
export function TourOffer({ username, allowed }: { username: string | null; allowed: readonly string[] }) {
  const tour = useTour();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!username) return;
    void Promise.resolve().then(() => {
      try {
        if (!window.localStorage.getItem(offerKey(username))) setOpen(true);
      } catch {
        // Storage unavailable: don't nag.
      }
    });
  }, [username]);

  function remember() {
    try {
      if (username) window.localStorage.setItem(offerKey(username), "1");
    } catch {
      // Not remembered; it may show once more.
    }
    setOpen(false);
  }

  if (!open || !username || tour.running || pathname.startsWith(TUTORIAL_ROUTE)) return null;
  return (
    <div className="tour-offer" role="region" aria-label="Tutorial">
      <span className="tour-offer-icon" aria-hidden="true"><Compass size={20} /></span>
      <p>Take a quick look around?</p>
      <div className="tour-offer-actions">
        <Button type="button" variant="quiet" size="small" onClick={remember}>Not now</Button>
        <Button type="button" size="small" onClick={() => { remember(); tour.start(welcomeSteps(allowed)); }}>Show me</Button>
      </div>
    </div>
  );
}
