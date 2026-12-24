/**
 * The Paused screen. While the server is switched off in an emergency it covers everything, the sign-in and lock
 * screens included; underneath, the person stays linked and nothing is cleared. It asks the server every 30 seconds,
 * and when FamilyAI comes back to the front, and goes away by itself when the answer is "on". Voice, the wake word
 * and Live stop asking the server meanwhile (lib/api.ts), and say it's paused.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { AccessibilityInfo, Animated, AppState, BackHandler, Easing, StyleSheet, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { getApiBase } from "@/lib/api";
import { checkPaused, isPaused, PAUSED_CHECK_MS, subscribePaused } from "@/lib/paused";
import { Press, Rise } from "./anim";
import { FONT } from "./fonts";
import { useReducedMotion } from "./motion";
import { useTheme } from "./theme";
import { BRAND, Mark, Title } from "./ui";

export const PAUSED_SAYING = "Paused";
export const PAUSED_LINE = "This is switched off for now. Please try again later.";

/** True while the server is paused. */
export function usePaused(): boolean {
  const [on, setOn] = useState(isPaused());
  useEffect(() => {
    setOn(isPaused());
    return subscribePaused(setOn);
  }, []);
  return on;
}

/** Mount once, last, in the root layout. Renders nothing while the server is on. `floating`: the small panel over other apps. */
export function PausedScreen({ floating = false }: { floating?: boolean }) {
  const paused = usePaused();
  // Asked on returning to the app whether or not we are paused: the answer can flip either way.
  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "active") void checkPaused(getApiBase());
    });
    return () => sub.remove();
  }, []);
  // While paused: ask every 30 seconds.
  useEffect(() => {
    if (!paused) return;
    const timer = setInterval(() => {
      if (AppState.currentState === "active") void checkPaused(getApiBase());
    }, PAUSED_CHECK_MS);
    // Back leaves the app rather than reaching a screen underneath.
    const back = BackHandler.addEventListener("hardwareBackPress", () => {
      BackHandler.exitApp();
      return true;
    });
    AccessibilityInfo.announceForAccessibility(`${PAUSED_SAYING}. ${PAUSED_LINE}`);
    return () => {
      clearInterval(timer);
      back.remove();
    };
  }, [paused]);
  if (!paused) return null;
  return <Cover floating={floating} />;
}

function Cover({ floating }: { floating: boolean }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const still = useReducedMotion();
  const [checking, setChecking] = useState(false);
  const [lastNo, setLastNo] = useState(false);
  const breath = useRef(new Animated.Value(0)).current;
  const fade = useRef(new Animated.Value(still ? 1 : 0)).current;

  useEffect(() => {
    if (still) { fade.setValue(1); return; }
    const run = Animated.timing(fade, { toValue: 1, duration: 280, easing: Easing.out(Easing.cubic), useNativeDriver: true });
    run.start();
    return () => run.stop();
  }, [fade, still]);

  // A slow breathing ring round the mark; still when "reduce motion" is on.
  useEffect(() => {
    if (still) { breath.setValue(0); return; }
    const loop = Animated.loop(Animated.sequence([
      Animated.timing(breath, { toValue: 1, duration: 1800, easing: Easing.inOut(Easing.quad), useNativeDriver: true }),
      Animated.timing(breath, { toValue: 0, duration: 1800, easing: Easing.inOut(Easing.quad), useNativeDriver: true }),
    ]));
    loop.start();
    return () => loop.stop();
  }, [breath, still]);

  const again = useCallback(async () => {
    if (checking) return;
    setChecking(true);
    const answer = await checkPaused(getApiBase());
    setChecking(false);
    setLastNo(answer !== false); // still paused (or no answer): say so softly
  }, [checking]);

  return (
    <Animated.View
      accessibilityViewIsModal
      importantForAccessibility="yes"
      style={[StyleSheet.absoluteFill, { opacity: fade, backgroundColor: floating ? colors.overlay : colors.bg, alignItems: "center", justifyContent: "center", paddingHorizontal: 32,
        paddingTop: floating ? 0 : insets.top, paddingBottom: floating ? 0 : insets.bottom, zIndex: 1000, elevation: 1000 }]}
      // Swallows every touch: nothing underneath can be reached.
      onStartShouldSetResponder={() => true}
    >
      <View accessible accessibilityRole="alert" accessibilityLiveRegion="polite" accessibilityLabel={`${PAUSED_SAYING}. ${PAUSED_LINE}`} style={[{ alignItems: "center", gap: 14 }, floating ? { backgroundColor: colors.bg, borderRadius: 28, paddingVertical: 24, paddingHorizontal: 20 } : null]}>
        <View style={{ width: 120, height: 120, alignItems: "center", justifyContent: "center" }}>
          <Animated.View
            style={{
              position: "absolute", width: 112, height: 112, borderRadius: 56, borderWidth: 2, borderColor: BRAND,
              opacity: breath.interpolate({ inputRange: [0, 1], outputRange: [0.18, 0.5] }),
              transform: [{ scale: breath.interpolate({ inputRange: [0, 1], outputRange: [0.92, 1.06] }) }],
            }}
          />
          <View style={{ width: 84, height: 84, borderRadius: 42, backgroundColor: colors.surface, alignItems: "center", justifyContent: "center" }}>
            <Mark size={44} />
          </View>
        </View>
        <Rise delay={80}><Title size={30}>{PAUSED_SAYING}</Title></Rise>
        <Rise delay={160}>
          <Text style={{ color: colors["text-secondary"], fontFamily: FONT.body, fontSize: 16, lineHeight: 23, textAlign: "center", maxWidth: 300 }}>{PAUSED_LINE}</Text>
        </Rise>
      </View>
      <Rise delay={240} style={{ marginTop: 28 }}>
        <Press
          accessibilityRole="button"
          accessibilityLabel="Check again"
          accessibilityState={{ busy: checking }}
          onPress={again}
          style={{ minHeight: 48, minWidth: 160, paddingHorizontal: 22, borderRadius: 24, alignItems: "center", justifyContent: "center", backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border }}
        >
          <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 15 }}>{checking ? "Checking…" : "Check again"}</Text>
        </Press>
      </Rise>
      <View style={{ height: 22, marginTop: 12 }}>
        {lastNo && !checking ? <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 13 }}>Still paused.</Text> : null}
      </View>
    </Animated.View>
  );
}
