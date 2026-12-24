import { useEffect, useRef } from "react";
import { Linking } from "react-native";
import { router, type Href } from "expo-router";
import { pathOf } from "./linkPath";

const SETTLED_MS = 3000;

/**
 * A link that arrives while FamilyAI is still checking or locked has no screens to open yet, and used to be lost:
 * it opened on Home. It's kept here and opened once FamilyAI is ready.
 */
export function useLinkKeeper(ready: boolean) {
  const waiting = useRef<string | null>(null);
  const isReady = useRef(ready);
  isReady.current = ready;
  const settled = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    const sub = Linking.addEventListener("url", ({ url }) => {
      waiting.current = pathOf(url);
      if (settled.current) clearTimeout(settled.current);
      // Already open, so the screen opens by itself; kept a moment in case FamilyAI locks as it comes forward.
      settled.current = isReady.current ? setTimeout(() => { waiting.current = null; }, SETTLED_MS) : null;
    });
    return () => {
      sub.remove();
      if (settled.current) clearTimeout(settled.current);
    };
  }, []);

  useEffect(() => {
    if (!ready) {
      if (settled.current) clearTimeout(settled.current);
      return;
    }
    const path = waiting.current;
    waiting.current = null;
    if (!path) return;
    const timer = setTimeout(() => router.navigate(path as Href), 0);
    return () => clearTimeout(timer);
  }, [ready]);
}
