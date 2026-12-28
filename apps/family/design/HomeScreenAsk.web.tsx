import { useEffect, useState, useSyncExternalStore } from "react";
import { Image, Modal, Text, View } from "react-native";
import { usePathname } from "expo-router";
import { Smartphone } from "lucide-react-native";
import { ADDED, mayAsk, phoneFrom } from "@/lib/homeScreen";
import { useSession } from "@/lib/session";
import { FONT } from "./fonts";
import { usePaused } from "./PausedScreen";
import { useTheme } from "./theme";
import { Body, PrimaryButton, Row, Rows, SecondaryButton } from "./ui";

type BrowserOffer = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: "accepted" | "dismissed" }> };

const KEPT = "fos.homeScreen";
const SETTLE_MS = 800;
const phone = phoneFrom(navigator.userAgent, navigator.maxTouchPoints);

/** Opened from the home screen rather than in a browser. */
const added = () => window.matchMedia("(display-mode: standalone)").matches || (navigator as { standalone?: boolean }).standalone === true;

function kept(): string | null {
  try { return localStorage.getItem(KEPT); } catch { return null; }
}
function keep(value: string) {
  try { localStorage.setItem(KEPT, value); } catch { /* private browsing: it asks again next time */ }
}

// Android browsers say once, early, that they can add the app. Kept here so nothing misses it.
let offer: BrowserOffer | null = null;
const listeners = new Set<() => void>();
function setOffer(next: BrowserOffer | null) {
  offer = next;
  listeners.forEach((tell) => tell());
}
window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  setOffer(event as BrowserOffer);
});
window.addEventListener("appinstalled", () => {
  keep(ADDED);
  setOffer(null);
});
const useOffer = () => useSyncExternalStore((tell) => {
  listeners.add(tell);
  return () => { listeners.delete(tell); };
}, () => offer);

/** Typing, or waiting for the console with a number on the screen. */
const inTheMiddle = () => sessionStorage.getItem("fos.waiting") !== null || /^(INPUT|TEXTAREA)$/.test(document.activeElement?.tagName || "");

/** Asks once per opening whether they want the app on their home screen (lib/homeScreen.ts decides when). */
export function HomeScreenAsk() {
  const { status, firstTime } = useSession();
  const path = usePathname();
  const browserOffer = useOffer();
  const paused = usePaused();
  const [open, setOpen] = useState(false);
  const [done, setDone] = useState(false);
  const calm = !paused && ((status === "signed-out" && path === "/") || (status === "signed-in" && !firstTime && path === "/home"));

  useEffect(() => {
    if (done || !calm) return;
    const timer = setTimeout(() => {
      if (!mayAsk({ phone, added: added(), kept: kept(), now: Date.now(), browserOffers: browserOffer !== null, busy: inTheMiddle() })) return;
      setDone(true);
      setOpen(true);
    }, SETTLE_MS);
    return () => clearTimeout(timer);
  }, [done, calm, browserOffer]);

  return <Ask open={open} onClose={() => setOpen(false)} />;
}

/** In Me, for anyone who said not now. */
export function HomeScreenRow() {
  const [open, setOpen] = useState(false);
  if (!phone || added()) return null;
  return (
    <>
      <View style={{ height: 12 }} />
      <Rows><Row icon={Smartphone} title="Add to your home screen" meta="Open it like an app" onPress={() => setOpen(true)} /></Rows>
      <Ask open={open} onClose={() => setOpen(false)} />
    </>
  );
}

function Ask({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { colors } = useTheme();
  const { status } = useSession();
  const browserOffer = useOffer();
  if (!open) return null;

  const close = (value: string) => {
    keep(value);
    onClose();
  };
  const notNow = () => close(String(Date.now()));
  async function add() {
    if (!browserOffer) return;
    setOffer(null); // a browser's offer works once
    await browserOffer.prompt();
    const { outcome } = await browserOffer.userChoice;
    close(outcome === "accepted" ? ADDED : String(Date.now()));
  }

  const steps = phone === "iphone"
    ? ["Tap Share. If you don't see it, tap ••• first.", "Scroll down, tap Add to Home Screen, then Add.", status === "signed-in" ? "Open it from there and sign in once more." : "Open it from there and sign in."]
    : ["Open your browser's menu.", "Tap Add to Home screen."];

  return (
    <Modal visible transparent animationType="fade" onRequestClose={notNow}>
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: 24, backgroundColor: colors.overlay }}>
        <View accessibilityViewIsModal style={{ width: "100%", maxWidth: 420, borderRadius: 28, padding: 24, gap: 10, alignItems: "center", backgroundColor: colors.elevated, borderWidth: 1, borderColor: colors.border }}>
          <Image source={require("../assets/brand/icon.png")} style={{ width: 64, height: 64, borderRadius: 17 }} accessibilityIgnoresInvertColors />
          <Text accessibilityRole="header" style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 21, textAlign: "center" }}>Add this to your home screen?</Text>
          <Body tone="secondary" style={{ textAlign: "center" }}>Open it like an app, without the browser.</Body>
          {browserOffer ? null : (
            <View style={{ alignSelf: "stretch", gap: 10, marginTop: 6 }}>
              {steps.map((step, i) => (
                <View key={step} style={{ flexDirection: "row", gap: 12 }}>
                  <Text style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 16, lineHeight: 23 }}>{i + 1}</Text>
                  <View style={{ flex: 1 }}><Body>{step}</Body></View>
                </View>
              ))}
            </View>
          )}
          <View style={{ alignSelf: "stretch", gap: 10, marginTop: 8 }}>
            {browserOffer ? <PrimaryButton label="Add" onPress={() => void add()} /> : <PrimaryButton label="I've added it" onPress={() => close(ADDED)} />}
            <SecondaryButton label="Not now" onPress={notNow} />
          </View>
        </View>
      </View>
    </Modal>
  );
}
