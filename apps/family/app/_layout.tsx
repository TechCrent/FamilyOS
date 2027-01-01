import { useEffect, useState } from "react";
import { StyleSheet, View } from "react-native";
import { type Href, router, useGlobalSearchParams, usePathname, useSegments } from "expo-router";
import { PageStack } from "@/design/PageStack";
import { useAmountsKeeper } from "@/design/HiddenAmounts";
import { StatusBar } from "expo-status-bar";
import { useFonts } from "expo-font";
import { ThemeProvider, useTheme } from "@/design/theme";
import { FONT_FILES } from "@/design/fonts";
import { Mark, ToastProvider } from "@/design/ui";
import { SessionProvider, useSession } from "@/lib/session";
import { UnreadProvider } from "@/lib/unread";
import { lockPhonesUpright } from "@/lib/orientation";
import { useFitScreen } from "@/lib/fitScreen";
import { useOtherAppInstalled } from "@/lib/otherApp";
import { noteTouch } from "@/lib/touchActivity";
import { OtherAppBlock } from "@/design/OtherAppBlock";
import { PushListener } from "@/design/PushListener";
import { PausedScreen } from "@/design/PausedScreen";
import { TourProvider } from "@/design/Tour";
import { PasskeyAsk } from "@/design/PasskeyAsk";
import { HomeScreenAsk } from "@/design/HomeScreenAsk";
import { TimeUp } from "@/design/TimeUp";
import { UpdateAsk } from "@/design/UpdateAsk";
import { NoticesAsk } from "@/design/NoticesAsk";
import { TourOffer } from "@/design/TourOffer";
import { PhoneLockOffer } from "@/design/PhoneLockOffer";
import { AlarmAsk } from "@/design/AlarmAsk";
import { useRingKeeper } from "@/lib/rings";
import { useZoneKeeper } from "@/lib/zone";
import { forgetPlace, keepPlace, placeFrom, settled, takePlace, visit } from "@/lib/comeBack";
import { useComeBackKeeper } from "@/lib/comeBackStore";
import { clearPreviews } from "@/lib/previewFile";

lockPhonesUpright();

/** The tabs: going back to one replaces Home; any other screen opens on top of it. */
const TABS = new Set(["finance", "messages", "more", "tasks"]);

/** Sends each session state to its screen: sign-in, unlock, or the app. */
function useSessionGate() {
  const { session, status, firstTime, twoStepBlocked } = useSession();
  const segments = useSegments();
  const path = usePathname();
  useAmountsKeeper(path, status === "signed-in");
  const params = useGlobalSearchParams();
  useComeBackKeeper(status, session?.username);
  // Pictures of private files don't outlive the app being closed or the person signing out.
  useEffect(() => { void clearPreviews(); }, [session?.username]);
  const place = placeFrom(path, segments as string[], params as Record<string, string | string[]>);
  useEffect(() => { if (status !== "loading" && status !== "signed-out") visit(path, place); }, [status, path, place]);
  useEffect(() => {
    if (status === "loading") return;
    const first = segments[0] as string | undefined;
    const atSignIn = first === undefined || first === "index";
    if (status === "signed-out") forgetPlace();
    if (status === "signed-out" && !atSignIn) router.replace("/");
    else if (status === "locked" && first !== "unlock") {
      // A link or a notice opened while locked, or where they were when it locked.
      keepPlace(visit(path, place));
      router.replace("/unlock");
    }
    else if (status === "signed-in" && twoStepBlocked) {
      // Past the deadline: nothing else opens until two-step sign-in is on.
      if (first !== "two-step") {
        if (router.canDismiss()) router.dismissAll();
        router.replace("/two-step");
      }
    } else if (status === "signed-in" && firstTime) {
      // Their own details come before the app.
      if (first !== "my-details") router.replace("/my-details");
    } else if (status === "signed-in" && (atSignIn || first === "unlock")) {
      const back = takePlace();
      if (back && TABS.has(back.split(/[/?]/)[1])) return router.replace(back as Href);
      router.replace("/home");
      if (back) router.push(back as Href);
    } else if (status === "signed-in") settled();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, firstTime, twoStepBlocked, segments]);
  return status;
}

/** Always a new copy of the page. One brought forward from further back keeps painting what it showed before
 *  (react-native-screens), so its old words show through the new ones. */
let copies = 0;
const fresh = () => String((copies += 1));

function RingKeeper() {
  useRingKeeper();
  useZoneKeeper();
  return null;
}

function RootStack() {
  const { colors } = useTheme();
  useFitScreen(colors.bg);
  const status = useSessionGate();
  const { firstTime, twoStepBlocked, timeUp } = useSession();
  const otherApp = useOtherAppInstalled();
  const [noticesSettled, setNoticesSettled] = useState(false);
  const light = colors.bg !== "#090909";
  if (status === "loading") {
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: colors.surface }}>
        <StatusBar style={light ? "dark" : "light"} />
        <Mark size={44} />
      </View>
    );
  }
  return (
    <>
      <StatusBar style={light ? "dark" : "light"} />
      <PageStack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.bg }, animation: "slide_from_right" }}>
        <PageStack.Screen name="index" options={{ animation: "fade" }} />
        <PageStack.Screen name="unlock" options={{ animation: "fade", gestureEnabled: false }} />
        <PageStack.Screen name="my-details" options={{ gestureEnabled: false }} />
        <PageStack.Screen name="two-step" options={{ gestureEnabled: !twoStepBlocked }} />
        <PageStack.Screen name="tutorial" />
        <PageStack.Screen name="update" getId={fresh} />
        <PageStack.Screen name="notifications" getId={fresh} />
        <PageStack.Screen name="(tabs)" options={{ animation: "fade" }} />
        <PageStack.Screen name="compose/photos" options={{ animation: "slide_from_bottom", contentStyle: { backgroundColor: "#000000" } }} />
        <PageStack.Screen name="compose/files" options={{ animation: "slide_from_bottom" }} />
        <PageStack.Screen name="viewer" options={{ animation: "fade", contentStyle: { backgroundColor: "#000000" } }} />
      </PageStack>
      <PushListener />
      <RingKeeper />
      <NoticesAsk homePath="/home" onSettled={() => setNoticesSettled(true)} />
      <TourOffer homePath="/home" wait={!noticesSettled} />
      <AlarmAsk ready={status === "signed-in" && !firstTime && !twoStepBlocked} />
      <PhoneLockOffer />
      <UpdateAsk ready={status === "signed-in" && !firstTime && !twoStepBlocked && otherApp === false} />
      <PasskeyAsk />
      <HomeScreenAsk />
      {timeUp && <View style={StyleSheet.absoluteFill}><TimeUp /></View>}
      {/* C82: the screens stay mounted (navigation needs them); the notice covers them while the other app is here. */}
      {otherApp !== false && (
        <View style={[StyleSheet.absoluteFill, { backgroundColor: colors.bg }]}>{otherApp && <OtherAppBlock />}</View>
      )}
    </>
  );
}

export default function RootLayout() {
  const [fontsLoaded, fontError] = useFonts(FONT_FILES);
  // If fonts fail, carry on with the system fonts rather than a blank screen.
  if (!fontsLoaded && !fontError) return null;
  return (
    // Any touch anywhere is someone using the app (lib/touchActivity.ts); it never takes the touch itself.
    <View style={styles.root} onStartShouldSetResponderCapture={touched} onMoveShouldSetResponderCapture={touched}>
      <ThemeProvider>
        <SessionProvider>
          <UnreadProvider>
            <ToastProvider>
              <TourProvider>
                <RootStack />
              </TourProvider>
            </ToastProvider>
          </UnreadProvider>
        </SessionProvider>
        {/* Over everything, the lock and sign-in screens too. */}
        <PausedScreen />
      </ThemeProvider>
    </View>
  );
}

function touched() {
  noteTouch();
  return false;
}

const styles = StyleSheet.create({ root: { flex: 1 } });
