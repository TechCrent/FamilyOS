import { View } from "react-native";
import { usePathname } from "expo-router";
import { PageStack } from "@/design/PageStack";
import { StatusBar } from "expo-status-bar";
import { useFonts } from "expo-font";
import { Gate } from "@/design/Gate";
import { PausedScreen } from "@/design/PausedScreen";
import { TourProvider } from "@/design/Tour";
import { UpdateAsk } from "@/design/UpdateAsk";
import { TourOffer } from "@/design/TourOffer";
import { ThemeProvider, useTheme } from "@/design/theme";
import { FONT_FILES } from "@/design/fonts";
import { ToastProvider } from "@/design/ui";
import { useJobKeeper } from "@/lib/job";
import { useLinkKeeper } from "@/lib/links";
import { SessionProvider, useSession } from "@/lib/session";
import { usePushKeeper } from "@/lib/push";
import { useRingKeeper } from "@/lib/rings";
import { useStatusBarKeeper } from "@/lib/statusBar";
import { VoiceProvider } from "@/lib/voice";
import { useWakeKeeper } from "@/lib/wake";
import { useZoneKeeper } from "@/lib/zone";

/** Always a new copy of the page. One brought forward from further back keeps painting what it showed before
 *  (react-native-screens), so its old words show through the new ones. */
let copies = 0;
const fresh = () => String((copies += 1));

function Root() {
  const { colors } = useTheme();
  const { status } = useSession();
  const light = colors.bg !== "#090909";
  useWakeKeeper();
  useLinkKeeper(status === "ready");
  useStatusBarKeeper(status === "ready", status === "unlinked" || status === "family-signed-out" || status === "no-family-app");
  useJobKeeper(status === "ready");
  usePushKeeper(status === "ready");
  useRingKeeper();
  useZoneKeeper();
  // The floating panel (/assist) shows over other apps, so nothing behind it is painted there.
  const path = usePathname();
  const floating = path === "/assist";
  return (
    <View style={{ flex: 1, backgroundColor: floating && status === "ready" ? "transparent" : colors.bg }}>
      <StatusBar style={light ? "dark" : "light"} />
      {status === "ready" ? (
        <PageStack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.bg }, animation: "slide_from_right" }}>
          {/* Only ever one Home: a link to it used to stack a second, which kept painting its first view. */}
          <PageStack.Screen name="index" getId={() => "home"} />
          {/* Only ever one panel: calling it again while it's open reaches the same one, with its chat. */}
          <PageStack.Screen name="assist" getId={() => "assist"} />
          <PageStack.Screen name="settings/update" getId={fresh} />
        </PageStack>
      ) : (
        <Gate status={status} />
      )}
      {status === "ready" && !floating ? <TourOffer ready /> : null}
      <UpdateAsk ready={status === "ready" && !floating && path !== "/listen"} />
    </View>
  );
}

function Paused() {
  return <PausedScreen floating={usePathname() === "/assist"} />;
}

export default function RootLayout() {
  const [fontsLoaded, fontError] = useFonts(FONT_FILES);
  if (!fontsLoaded && !fontError) return null;
  return (
    <ThemeProvider>
      <SessionProvider>
        <VoiceProvider>
          <ToastProvider>
            <TourProvider>
              <Root />
            </TourProvider>
            {/* Over everything, the tour, the lock and sign-in screens too. */}
            <Paused />
          </ToastProvider>
        </VoiceProvider>
      </SessionProvider>
    </ThemeProvider>
  );
}
