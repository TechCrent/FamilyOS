/**
 * "Take a quick look around?": offered once, at first sign-in on this phone and account (an identical copy
 * lives in both apps). Never over first sign-in details, the lock, a set-up, or a link or notice that opened
 * something: it waits for the app's own Home to sit quietly for a moment. Always reachable later from the Tutorial page.
 */
import { useEffect, useRef, useState } from "react";
import { Animated, Easing, Text, View } from "react-native";
import * as SecureStore from "expo-secure-store";
import { router, usePathname, useSegments } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useSession } from "@/lib/session";
import { shouldOffer } from "@/lib/tour";
import { useTheme } from "./theme";
import { FONT } from "./fonts";
import { BRAND, INK } from "./ui";
import { Tap } from "./Motion";
import { useReducedMotion } from "./motionSetting";
import { useTour } from "./Tour";

const QUIET_MS = 2500;
const keyFor = (username: string) => `tour.seen.${username.replace(/[^A-Za-z0-9._-]/g, "_")}`;

export function TourOffer({ homePath }: { homePath: string }) {
  const { status, firstTime, session } = useSession();
  const path = usePathname();
  const segments = useSegments();
  const tour = useTour();
  const [seen, setSeen] = useState<boolean | null>(null);
  const [open, setOpen] = useState(false);
  const username = session?.username;

  useEffect(() => {
    let live = true;
    setSeen(null);
    setOpen(false);
    if (!username) return;
    SecureStore.getItemAsync(keyFor(username)).then((v) => live && setSeen(v === "1")).catch(() => live && setSeen(true));
    return () => { live = false; };
  }, [username]);

  const ready = seen === false && shouldOffer({
    seen: false, signedIn: status === "signed-in", firstTime, firstSegment: segments[0] as string | undefined, path, homePath, running: tour.running,
  });
  useEffect(() => {
    if (!ready || !username) return;
    const timer = setTimeout(() => {
      setOpen(true);
      setSeen(true);
      void SecureStore.setItemAsync(keyFor(username), "1").catch(() => undefined); // offered once, whatever they answer
    }, QUIET_MS);
    return () => clearTimeout(timer);
  }, [ready, username]);

  // Anything else coming in front (a link, a notice, the lock) takes the offer away.
  const here = useRef(path);
  useEffect(() => {
    if (path !== here.current && open) setOpen(false);
    here.current = path;
  }, [path, open]);

  if (!open || status !== "signed-in") return null;
  return <Offer onYes={() => { setOpen(false); router.push("/tutorial"); }} onNo={() => setOpen(false)} />;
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
        position: "absolute", left: 16, right: 16, bottom: insets.bottom + 96, zIndex: 800, elevation: 800, borderRadius: 22, padding: 16, gap: 12,
        backgroundColor: colors.elevated, borderWidth: 1, borderColor: colors.border,
        opacity: rise, transform: [{ translateY: rise.interpolate({ inputRange: [0, 1], outputRange: [24, 0] }) }],
      }}
    >
      <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 17 }}>Take a quick look around?</Text>
      <View style={{ flexDirection: "row", gap: 10, justifyContent: "flex-end" }}>
        <Tap accessibilityRole="button" accessibilityLabel="Not now" onPress={onNo} style={{ minHeight: 44, minWidth: 96, borderRadius: 22, alignItems: "center", justifyContent: "center", borderWidth: 1, borderColor: colors.border }}>
          <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 15 }}>Not now</Text>
        </Tap>
        <Tap accessibilityRole="button" accessibilityLabel="Yes, take a look" onPress={onYes} style={{ minHeight: 44, minWidth: 96, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: BRAND }}>
          <Text style={{ color: INK, fontFamily: FONT.bold, fontSize: 15 }}>Yes</Text>
        </Tap>
      </View>
    </Animated.View>
  );
}
