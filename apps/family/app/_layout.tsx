import { useEffect } from "react";
import { StyleSheet, View } from "react-native";
import { type Href, router, Stack, useGlobalSearchParams, usePathname, useSegments } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useFonts } from "expo-font";
import { ThemeProvider, useTheme } from "@/design/theme";
import { FONT_FILES } from "@/design/fonts";
import { Mark, ToastProvider } from "@/design/ui";
import { SessionProvider, useSession } from "@/lib/session";
import { UnreadProvider } from "@/lib/unread";
import { lockPhonesUpright } from "@/lib/orientation";
import { useOtherAppInstalled } from "@/lib/otherApp";
import { noteTouch } from "@/lib/touchActivity";
import { OtherAppBlock } from "@/design/OtherAppBlock";
import { PushListener } from "@/design/PushListener";
import { PausedScreen } from "@/design/PausedScreen";
import { TourProvider } from "@/design/Tour";
import { UpdateAsk } from "@/design/UpdateAsk";
import { TourOffer } from "@/design/TourOffer";
import { forgetPlace, keepPlace, placeFrom, takePlace } from "@/lib/comeBack";

lockPhonesUpright();

/** The tabs: going back to one replaces Home; any other screen opens on top of it. */
const TABS = new Set(["ai", "finance", "messages", "more", "tasks"]);

/** Sends each session state to its screen: sign-in, unlock, or the app. */
function useSessionGate() {
  const { status, firstTime, twoStepBlocked } = useSession();
  const segments = useSegments();
  const path = usePathname();
  const params = useGlobalSearchParams();
  useEffect(() => {
    if (status === "loading") return;
    const first = segments[0] as string | undefined;
    const atSignIn = first === undefined || first === "index";
    if (status === "signed-out") forgetPlace();
    if (status === "signed-out" && !atSignIn) router.replace("/");
    else if (status === "locked" && first !== "unlock") {
      // A link or a notice opened while locked, or where they were when it locked.
      keepPlace(placeFrom(path, segments as string[], params as Record<string, string | string[]>));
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
      const place = first === "unlock" ? takePlace() : null;
      if (place && TABS.has(place.split(/[/?]/)[1])) return router.replace(place as Href);
      router.replace("/home");
      if (place) router.push(place as Href);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, firstTime, twoStepBlocked, segments]);
  return status;
}

/** Always a new copy of the page. One brought forward from further back keeps painting what it showed before
 *  (react-native-screens), so its old words show through the new ones. */
let copies = 0;
const fresh = () => String((copies += 1));

function RootStack() {
  const { colors } = useTheme();
  const status = useSessionGate();
  const { firstTime, twoStepBlocked } = useSession();
  const otherApp = useOtherAppInstalled();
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
      <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.bg }, animation: "slide_from_right" }}>
        <Stack.Screen name="index" options={{ animation: "fade" }} />
        <Stack.Screen name="unlock" options={{ animation: "fade", gestureEnabled: false }} />
        <Stack.Screen name="my-details" options={{ gestureEnabled: false }} />
        <Stack.Screen name="two-step" options={{ gestureEnabled: !twoStepBlocked }} />
        <Stack.Screen name="tutorial" />
        <Stack.Screen name="update" getId={fresh} />
        <Stack.Screen name="notifications" getId={fresh} />
        <Stack.Screen name="(tabs)" options={{ animation: "fade" }} />
        <Stack.Screen name="compose/photos" options={{ animation: "slide_from_bottom", contentStyle: { backgroundColor: "#000000" } }} />
        <Stack.Screen name="compose/files" options={{ animation: "slide_from_bottom" }} />
        <Stack.Screen name="viewer" options={{ animation: "fade", contentStyle: { backgroundColor: "#000000" } }} />
      </Stack>
      <PushListener />
      <TourOffer homePath="/home" />
      <UpdateAsk ready={status === "signed-in" && !firstTime && !twoStepBlocked && otherApp === false} />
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
