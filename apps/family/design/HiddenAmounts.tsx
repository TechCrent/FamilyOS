/**
 * Balances and totals stay hidden ("GHS *****") until you tap the eye. They hide again when you leave the screen or the phone goes to the background.
 */
import { useCallback, useEffect, useState } from "react";
import { AppState, Pressable } from "react-native";
import { useFocusEffect } from "expo-router";
import { Eye, EyeOff } from "lucide-react-native";
import { hideAmount } from "@/lib/finance";
import { useTheme } from "./theme";

export function useHiddenAmounts() {
  const [shown, setShown] = useState(false);
  // Leaving the screen hides them.
  useFocusEffect(useCallback(() => () => setShown(false), []));
  // So does locking the phone or switching apps.
  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) => {
      if (state !== "active") setShown(false);
    });
    return () => sub.remove();
  }, []);
  return {
    shown,
    toggle: () => setShown((v) => !v),
    /** The amount, or its currency and asterisks while hidden. */
    mask: (text: string) => (shown ? text : hideAmount(text)),
  };
}

/** The eye shows the state: closed while balances are hidden, open while they show. */
export function EyeButton({ shown, onToggle, color }: { shown: boolean; onToggle: () => void; color?: string }) {
  const { colors } = useTheme();
  const I = shown ? Eye : EyeOff;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={shown ? "Hide balances" : "Show balances"}
      accessibilityState={{ expanded: shown }}
      onPress={onToggle}
      hitSlop={10}
      style={({ pressed }) => ({ width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center", opacity: pressed ? 0.6 : 1 })}
    >
      <I size={22} color={color || colors["text-secondary"]} strokeWidth={1.75} />
    </Pressable>
  );
}
