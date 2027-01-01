/**
 * Balances and totals stay hidden ("GHS *****") until you tap the eye. One tap shows them on
 * every money page, and they stay shown while you move between those pages. They hide again when you leave them,
 * switch to another app, turn the screen off, or the app locks. Never saved: the app always opens with them hidden.
 */
import { useEffect, useRef, useSyncExternalStore } from "react";
import { AppState, Pressable } from "react-native";
import { Eye, EyeOff } from "lucide-react-native";
import { hideAmount } from "@/lib/finance";
import { sectionOf } from "@/lib/moneyPages";
import { askingPasskey } from "@/lib/passkeyState";
import { ON_WEB } from "@/lib/onWeb";
import { useTheme } from "./theme";

let shownNow = false;
const listeners = new Set<() => void>();
function set(shown: boolean) {
  if (shown === shownNow) return;
  shownNow = shown;
  listeners.forEach((tell) => tell());
}
const subscribe = (tell: () => void) => {
  listeners.add(tell);
  return () => { listeners.delete(tell); };
};
const toggle = () => set(!shownNow);
const hide = () => set(false);

export function useHiddenAmounts() {
  const shown = useSyncExternalStore(subscribe, () => shownNow, () => false);
  return {
    shown,
    toggle,
    /** The amount, or its currency and asterisks while hidden. */
    mask: (text: string) => (shown ? text : hideAmount(text)),
  };
}

/** Kept once, at the root: hides the amounts when it is time to. */
export function useAmountsKeeper(path: string, signedIn: boolean) {
  const section = sectionOf(path);
  const last = useRef(section);
  useEffect(() => {
    if (last.current !== section) hide();
    last.current = section;
  }, [section]);
  useEffect(() => { if (!signedIn) hide(); }, [signedIn]);
  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) => { if (state !== "active") hide(); });
    if (!ON_WEB) return () => sub.remove();
    // A browser window can stay in view behind another program. The passkey prompt also takes the focus, but isn't leaving.
    const away = () => { if (!askingPasskey()) hide(); };
    window.addEventListener("blur", away);
    return () => { sub.remove(); window.removeEventListener("blur", away); };
  }, []);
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
