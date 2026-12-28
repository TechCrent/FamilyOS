import { useEffect } from "react";

/** In a browser, notices are switched on under Me: the browser only answers a press. */
export function NoticesAsk({ onSettled }: { homePath: string; onSettled: () => void }) {
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => onSettled(), []);
  return null;
}
