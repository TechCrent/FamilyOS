import { useEffect, useState } from "react";
import { AccessibilityInfo } from "react-native";

/** The phone's "reduce motion" setting, kept up to date (Batch 13.2). Looping and sliding motion stops when on. */
export function useReducedMotion() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    let live = true;
    AccessibilityInfo.isReduceMotionEnabled().then((on) => live && setReduced(on)).catch(() => undefined);
    const sub = AccessibilityInfo.addEventListener("reduceMotionChanged", setReduced);
    return () => {
      live = false;
      sub.remove();
    };
  }, []);
  return reduced;
}
