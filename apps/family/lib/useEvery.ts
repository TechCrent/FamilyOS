import { useCallback, useRef } from "react";
import { AppState } from "react-native";
import { useFocusEffect } from "expo-router";

/**
 * Run `fn` every `ms` while this screen is in front and the app is open (Batch 13.5: notifications and
 * approvals refresh every 30 s while on screen). Nothing runs in the background or on other screens.
 */
export function useEvery(fn: () => void, ms = 30_000) {
  const latest = useRef(fn);
  latest.current = fn;
  useFocusEffect(useCallback(() => {
    const tick = setInterval(() => {
      if (AppState.currentState === "active") latest.current();
    }, ms);
    return () => clearInterval(tick);
  }, [ms]));
}
