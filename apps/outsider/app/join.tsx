import { useCallback, useEffect, useRef, useState } from "react";
import { ActivityIndicator, AppState, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import * as SecureStore from "expo-secure-store";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { apiFetch } from "@/lib/api";
import { deviceLabel, getDeviceId } from "@/lib/device";
import { inviteCode, type JoinResult } from "@/lib/invite";
import { useTheme } from "@/design/theme";
import { Body, Mark, PrimaryButton, Title } from "@/design/ui";

/** The invite stays on the phone while it waits, so closing the app doesn't lose it. */
const INVITE_KEY = "fos.circle.invite";
const CHECK_EVERY_MS = 10000;

type View_ = { state: "checking" } | { state: "waiting"; name: string } | { state: "refused" } | { state: "invalid" };

/** Opened from the invite QR: waits for the family's approval, then goes on to sign in with the code it receives. */
export default function JoinScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const params = useLocalSearchParams<{ code?: string }>();
  const [view, setView] = useState<View_>({ state: "checking" });
  const busy = useRef(false);

  const check = useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    try {
      const fromLink = inviteCode(params.code);
      if (fromLink) await SecureStore.setItemAsync(INVITE_KEY, fromLink);
      const code = fromLink || inviteCode((await SecureStore.getItemAsync(INVITE_KEY)) || undefined);
      if (!code) {
        setView({ state: "invalid" });
        return;
      }
      const result = await apiFetch<JoinResult>("/circle/join/", {
        method: "POST",
        body: JSON.stringify({ code, device_fingerprint: await getDeviceId(), device_label: deviceLabel() }),
      });
      if (result.status === "waiting") {
        setView({ state: "waiting", name: result.name });
        return;
      }
      await SecureStore.deleteItemAsync(INVITE_KEY);
      if (result.status === "refused") setView({ state: "refused" });
      else if (result.status === "approved") router.replace({ pathname: "/", params: { username: result.username, handoff: result.handoff_code } });
      else router.replace({ pathname: "/", params: { username: result.username } });
    } catch (err) {
      // A network blip keeps waiting; a code the server refuses is gone for good.
      if ((err as { code?: string }).code === "network_error") return;
      await SecureStore.deleteItemAsync(INVITE_KEY);
      setView({ state: "invalid" });
    } finally {
      busy.current = false;
    }
  }, [params.code]);

  useEffect(() => {
    void check();
    const timer = setInterval(() => void check(), CHECK_EVERY_MS);
    const sub = AppState.addEventListener("change", (s) => {
      if (s === "active") void check();
    });
    return () => {
      clearInterval(timer);
      sub.remove();
    };
  }, [check]);

  const title = view.state === "waiting" ? "Waiting for approval"
    : view.state === "refused" ? "Not approved"
    : view.state === "invalid" ? "This invite isn't valid" : "Checking your invite";
  const text = view.state === "waiting" ? `Welcome, ${view.name}. You'll go on to sign in once it's approved.`
    : view.state === "refused" ? "This invite wasn't approved."
    : view.state === "invalid" ? "Ask the person who invited you for a new one." : "";

  return (
    <View style={{ flex: 1, backgroundColor: colors.bg, paddingTop: insets.top + 24, paddingBottom: insets.bottom + 24, paddingHorizontal: 24 }}>
      <Mark size={40} />
      <View style={{ flex: 1, justifyContent: "center", alignItems: "center", gap: 16 }} accessibilityLiveRegion="polite">
        {view.state === "checking" || view.state === "waiting" ? <ActivityIndicator color={colors.accent} size="large" /> : null}
        <Title size={26}>{title}</Title>
        {text ? <Body tone="secondary" style={{ textAlign: "center" }}>{text}</Body> : null}
      </View>
      {view.state === "refused" || view.state === "invalid" ? <PrimaryButton label="Go to sign in" onPress={() => router.replace("/")} /> : null}
    </View>
  );
}
