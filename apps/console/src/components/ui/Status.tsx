import type { ReactNode } from "react";
import type { StatusTone } from "@/lib/format";

/** A status is a word. The tone dot reinforces it; colour is never the only signal (F.11). */
export function Status({ children, tone = "neutral" }: { children: ReactNode; tone?: StatusTone }) {
  return (
    <span className={`ui-status tone-${tone}`}>
      {tone !== "neutral" ? <span className="status-dot" aria-hidden="true" /> : null}
      {children}
    </span>
  );
}
