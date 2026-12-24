import { useCallback, useRef } from "react";
import { AppState } from "react-native";
import { useFocusEffect } from "expo-router";

/**
 * Run `fn` each time the screen comes back into view, skipping the first show (the initial load),
 * and when the app comes back to the front while this screen is showing: a change made elsewhere
 * (the console, another phone) shows without leaving the screen.
 */
export function useRefocus(fn: () => void) {
  const seen = useRef(false);
  const latest = useRef(fn);
  latest.current = fn;
  useFocusEffect(
    useCallback(() => {
      if (seen.current) latest.current();
      seen.current = true;
      let last = AppState.currentState;
      const sub = AppState.addEventListener("change", (state) => {
        if (state === "active" && last !== "active") latest.current();
        last = state;
      });
      return () => sub.remove();
    }, []),
  );
}
