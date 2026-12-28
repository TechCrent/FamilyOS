import type { ReactNode } from "react";
import type { StatusTone } from "@/lib/format";

/** A status is a word. The tone dot reinforces it; colour is never the only signal (F.11).
 *  `asOnHome` gives a task the same dots as "For you" on Home: gray, yellow, red and green. */
export function Status({ children, tone = "neutral", asOnHome = false }: { children: ReactNode; tone?: StatusTone; asOnHome?: boolean }) {
  return (
    <span className={`ui-status tone-${tone}${asOnHome ? " as-on-home" : ""}`}>
      {tone !== "neutral" || asOnHome ? <span className="status-dot" aria-hidden="true" /> : null}
      {children}
    </span>
  );
}
