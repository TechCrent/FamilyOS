/**
 * The Paused screen (an identical copy lives in both apps). While the server is switched off in an
 * emergency it covers everything, the sign-in and lock screens included; underneath, the person stays
 * signed in and nothing is cleared. It asks the server every 30 seconds, and when the app comes back to
 * the front, and goes away by itself when the answer is "on".
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { AccessibilityInfo, Animated, AppState, BackHandler, Easing, StyleSheet, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { API_BASE } from "@/lib/api";
import { checkPaused, isPaused, PAUSED_CHECK_MS, subscribePaused } from "@/lib/paused";
import { useTheme } from "./theme";
import { FONT } from "./fonts";
import { BRAND, Mark, Title } from "./ui";
import { Appear, Tap } from "./Motion";
import { useReducedMotion } from "./motionSetting";

const SAYING = "Paused";
const LINE = "This is switched off for now. Please try again later.";

/** True while the server is paused. */
export function usePaused(): boolean {
  const [on, setOn] = useState(isPaused());
  useEffect(() => {
    setOn(isPaused());
    return subscribePaused(setOn);
  }, []);
  return on;
}

/** Mount once, last, in the root layout. Renders nothing while the server is on. */
export function PausedScreen() {
  const paused = usePaused();
  // Asked on returning to the app whether or not we are paused: the answer can flip either way.
  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "active") void checkPaused(API_BASE);
    });
    return () => sub.remove();
  }, []);
  // While paused: ask every 30 seconds. The first ask comes a moment after it appears.
  useEffect(() => {
    if (!paused) return;
    const timer = setInterval(() => {
      if (AppState.currentState === "active") void checkPaused(API_BASE);
    }, PAUSED_CHECK_MS);
    // Back leaves the app rather than reaching a screen underneath.
    const back = BackHandler.addEventListener("hardwareBackPress", () => {
      BackHandler.exitApp();
      return true;
    });
    AccessibilityInfo.announceForAccessibility(`${SAYING}. ${LINE}`);
    return () => {
      clearInterval(timer);
      back.remove();
    };
  }, [paused]);
  if (!paused) return null;
  return <Cover />;
}

function Cover() {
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
    const answer = await checkPaused(API_BASE);
    setChecking(false);
    setLastNo(answer !== false); // still paused (or no answer): say so softly
  }, [checking]);

  return (
    <Animated.View
      accessibilityViewIsModal
      importantForAccessibility="yes"
      style={[StyleSheet.absoluteFill, { opacity: fade, backgroundColor: colors.bg, alignItems: "center", justifyContent: "center", paddingHorizontal: 32, paddingTop: insets.top, paddingBottom: insets.bottom, zIndex: 1000, elevation: 1000 }]}
      // Swallows every touch: nothing underneath can be reached.
      onStartShouldSetResponder={() => true}
    >
      <View accessible accessibilityRole="alert" accessibilityLiveRegion="polite" accessibilityLabel={`${SAYING}. ${LINE}`} style={{ alignItems: "center", gap: 14 }}>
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
        <Appear index={1}><Title size={30}>{SAYING}</Title></Appear>
        <Appear index={2}>
          <Text style={{ color: colors["text-secondary"], fontFamily: FONT.body, fontSize: 16, lineHeight: 23, textAlign: "center", maxWidth: 300 }}>{LINE}</Text>
        </Appear>
      </View>
      <Appear index={3} style={{ marginTop: 28 }}>
        <Tap
          accessibilityRole="button"
          accessibilityLabel="Check again"
          accessibilityState={{ busy: checking }}
          onPress={again}
          style={{ minHeight: 48, minWidth: 160, paddingHorizontal: 22, borderRadius: 24, alignItems: "center", justifyContent: "center", backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border }}
        >
          <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 15 }}>{checking ? "Checking…" : "Check again"}</Text>
        </Tap>
      </Appear>
      <View style={{ height: 22, marginTop: 12 }}>
        {lastNo && !checking ? <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 13 }}>Still paused.</Text> : null}
      </View>
    </Animated.View>
  );
}
