/**
 * "Take a quick look around?": offered once, when FamilyAI is linked and open on Home with nothing else in front, and
 * after Home has sat quietly for a moment. Always reachable later from Settings, Tutorial.
 */
import { useEffect, useRef, useState } from "react";
import { Animated, Easing, Text, View } from "react-native";
import { router, usePathname } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { isPaused } from "@/lib/paused";
import { loadTourSeen, offerNow, saveTourSeen } from "@/lib/tourOffer";
import { Press } from "./anim";
import { FONT } from "./fonts";
import { useReducedMotion } from "./motion";
import { useTheme } from "./theme";
import { useTour } from "./Tour";
import { BRAND, INK } from "./ui";

const QUIET_MS = 2500;

export function TourOffer({ ready }: { ready: boolean }) {
  const path = usePathname();
  const tour = useTour();
  const [seen, setSeen] = useState<boolean | null>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let live = true;
    void loadTourSeen().then((v) => live && setSeen(v));
    return () => { live = false; };
  }, [ready]);

  const now = seen === false && offerNow({ seen: false, ready, path, running: tour.running, paused: isPaused() });
  useEffect(() => {
    if (!now) return;
    const timer = setTimeout(() => {
      setOpen(true);
      setSeen(true);
      void saveTourSeen(); // offered once, whatever they answer
    }, QUIET_MS);
    return () => clearTimeout(timer);
  }, [now]);

  // Anything else coming in front takes the offer away.
  const here = useRef(path);
  useEffect(() => {
    if (path !== here.current && open) setOpen(false);
    here.current = path;
  }, [path, open]);

  if (!open || !ready) return null;
  return <Offer onYes={() => { setOpen(false); router.push("/settings/tutorial"); }} onNo={() => setOpen(false)} />;
}

function Offer({ onYes, onNo }: { onYes: () => void; onNo: () => void }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const still = useReducedMotion();
  const rise = useRef(new Animated.Value(still ? 1 : 0)).current;
  useEffect(() => {
    if (still) { rise.setValue(1); return; }
    const run = Animated.timing(rise, { toValue: 1, duration: 320, easing: Easing.out(Easing.back(1.1)), useNativeDriver: true });
    run.start();
    return () => run.stop();
  }, [rise, still]);
  return (
    <Animated.View
      accessibilityLiveRegion="polite"
      style={{
        position: "absolute", left: 16, right: 16, bottom: insets.bottom + 110, zIndex: 800, elevation: 800, borderRadius: 22, padding: 16, gap: 12,
        backgroundColor: colors.elevated, borderWidth: 1, borderColor: colors.border,
        opacity: rise, transform: [{ translateY: rise.interpolate({ inputRange: [0, 1], outputRange: [24, 0] }) }],
      }}
    >
      <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 17 }}>Take a quick look around?</Text>
      <View style={{ flexDirection: "row", gap: 10, justifyContent: "flex-end" }}>
        <Press accessibilityRole="button" accessibilityLabel="Not now" onPress={onNo} style={{ minHeight: 44, minWidth: 96, borderRadius: 22, alignItems: "center", justifyContent: "center", borderWidth: 1, borderColor: colors.border }}>
          <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 15 }}>Not now</Text>
        </Press>
        <Press accessibilityRole="button" accessibilityLabel="Yes, take a look" onPress={onYes} style={{ minHeight: 44, minWidth: 96, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: BRAND }}>
          <Text style={{ color: INK, fontFamily: FONT.bold, fontSize: 15 }}>Yes</Text>
        </Press>
      </View>
    </Animated.View>
  );
}
