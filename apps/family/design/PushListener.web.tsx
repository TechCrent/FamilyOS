import { useEffect } from "react";
import { useUnread } from "@/lib/unread";

/** Refreshes the bell when a notice arrives while the page is open. Opening one is the service worker's part (sw.js). */
export function PushListener() {
  const unread = useUnread();
  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;
    const came = () => unread.refresh();
    navigator.serviceWorker.addEventListener("message", came);
    return () => navigator.serviceWorker.removeEventListener("message", came);
  }, [unread]);
  return null;
}
