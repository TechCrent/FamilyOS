"use client";

import type { ReactNode } from "react";
import { X } from "lucide-react";
import { GENERIC_TEXT, OFFLINE_TEXT, isNetworkText, isTechnical } from "@/lib/plainError";

/**
 * A result that must stay on screen until the person dismisses it, such as a ballot receipt
 * or what an action did not do ("Nobody was appointed"). Not a toast: it does not fade.
 * One that can be dismissed is the result of an action, so it gets the tick unless `tone` says otherwise.
 */
export function Notice({ children, tone, onDismiss }: { children: ReactNode; tone?: "done" | "info" | "error"; onDismiss?: () => void }) {
  const kind = tone ?? (onDismiss ? "done" : "info");
  return (
    <div className={`notice notice-${kind}`} role={kind === "error" ? "alert" : "status"}>
      <div className="notice-body">{kind === "error" && typeof children === "string" ? (isNetworkText(children) ? OFFLINE_TEXT : isTechnical(children) ? GENERIC_TEXT : children) : children}</div>
      {onDismiss ? (
        <button type="button" className="notice-close" aria-label="Dismiss" onClick={onDismiss}>
          <X size={16} aria-hidden="true" />
        </button>
      ) : null}
    </div>
  );
}
