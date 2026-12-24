import { useCallback, useEffect, useRef, useState } from "react";
import { AppState, Image, Modal, Text, View } from "react-native";
import { type Href, router } from "expo-router";
import { AppUpdater } from "@/modules/app-updater";
import { dueToAsk, megabytes, type Build } from "@/lib/updateLogic";
import { UPDATE_PAGE, useUpdateAccess } from "@/lib/updatePlace";
import { installedVersion, lookForUpdate } from "@/lib/updates";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { Body, Meta, PrimaryButton, SecondaryButton } from "./ui";

/**
 * "Update available": asked each time an old version is opened. Update opens the update page and
 * starts the download; Later closes it until the app is next opened. The three apps have the same file.
 */
export function UpdateAsk({ ready }: { ready: boolean }) {
  const { colors } = useTheme();
  const { call } = useUpdateAccess();
  const [found, setFound] = useState<Build | null>(null);
  const asked = useRef<number | null>(null);
  const busy = useRef(false);
  const live = useRef(call);
  live.current = call;

  const look = useCallback(async () => {
    if (busy.current || !AppUpdater || !dueToAsk(asked.current, Date.now()) || AppUpdater.state()?.phase === "downloading") return;
    busy.current = true;
    try {
      setFound(await lookForUpdate(live.current));
      asked.current = Date.now();
    } catch {
      // Offline or paused: it asks when the app is next opened.
    } finally {
      busy.current = false;
    }
  }, []);

  useEffect(() => {
    if (!ready) return setFound(null);
    void look();
    const sub = AppState.addEventListener("change", (s) => { if (s === "active") void look(); });
    return () => sub.remove();
  }, [look, ready]);

  if (!ready || !found) return null;
  const later = () => setFound(null);
  return (
    <Modal visible transparent animationType="fade" statusBarTranslucent onRequestClose={later}>
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: 24, backgroundColor: colors.overlay }}>
        <View accessibilityViewIsModal style={{ alignSelf: "stretch", maxWidth: 420, borderRadius: 28, padding: 24, gap: 10, alignItems: "center", backgroundColor: colors.elevated, borderWidth: 1, borderColor: colors.border }}>
          <Image source={require("../assets/brand/icon.png")} style={{ width: 64, height: 64, borderRadius: 17 }} accessibilityIgnoresInvertColors />
          <Text accessibilityRole="header" style={{ color: colors.text, fontFamily: FONT.bold, fontSize: 21, textAlign: "center" }}>Update available</Text>
          <Meta>{`${installedVersion()?.name || ""} → ${found.version} · ${megabytes(found.size)}`}</Meta>
          {found.notes ? <Body tone="secondary" style={{ textAlign: "center" }} lines={6}>{found.notes}</Body> : null}
          <View style={{ alignSelf: "stretch", gap: 10, marginTop: 8 }}>
            <PrimaryButton label="Update" onPress={() => { later(); router.push(UPDATE_PAGE as Href); }} />
            <SecondaryButton label="Later" onPress={later} />
          </View>
        </View>
      </View>
    </Modal>
  );
}
