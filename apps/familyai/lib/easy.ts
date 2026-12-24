import { useCallback, useState } from "react";
import { AppState, Linking, PermissionsAndroid, Platform, type Permission } from "react-native";
import { useFocusEffect } from "expo-router";
import { PhoneActions } from "@/modules/phone-actions";
import { Voice } from "@/modules/voice";

/** Easy mode's setup (ADR 0005 C64): Android makes the person allow each thing, so this shows what's left and asks. */
export type Step = { id: string; title: string; why: string; done: boolean };

const P = PermissionsAndroid.PERMISSIONS;
const BASICS = [P.RECORD_AUDIO, P.READ_CONTACTS, P.READ_SMS, P.READ_CALL_LOG,
  ...(Number(Platform.Version) >= 33 ? ["android.permission.POST_NOTIFICATIONS"] : [])] as Permission[];

async function stepsNow(): Promise<Step[]> {
  const allowed = await Promise.all(BASICS.map((p) => PermissionsAndroid.check(p)));
  const wake = Voice?.wakeStatus?.();
  return [
    { id: "basics", title: "Hear you and find people", why: "Tap Allow each time Android asks.", done: allowed.every(Boolean) },
    ...(wake ? [{ id: "over", title: "Show over other apps", why: "Find FamilyAI in the list and turn it on.", done: wake.can_open }] : []),
    { id: "notes", title: "Read notifications", why: "Find FamilyAI in the list and turn it on.", done: Boolean(PhoneActions?.notificationAccess?.()) },
    { id: "apps", title: "Use apps for you", why: "Tap Installed apps, then FamilyAI, and turn it on.", done: Boolean(PhoneActions?.agentReady?.()) },
    ...(wake ? [{ id: "background", title: "Keep working when the screen is off", why: "Tap Allow.", done: wake.unrestricted }] : []),
  ];
}

export function useEasySteps() {
  const [steps, setSteps] = useState<Step[] | null>(null);
  const refresh = useCallback(() => void stepsNow().then(setSteps), []);
  // Again each time the person comes back from Android's settings.
  useFocusEffect(useCallback(() => {
    refresh();
    const sub = AppState.addEventListener("change", (s) => s === "active" && refresh());
    return () => sub.remove();
  }, [refresh]));
  const allow = useCallback(async (id: string) => {
    if (id === "basics") {
      const answers = await PermissionsAndroid.requestMultiple(BASICS);
      // Refused before, so Android no longer asks: its own page for FamilyAI is the only way.
      if (Object.values(answers).some((a) => a === PermissionsAndroid.RESULTS.NEVER_ASK_AGAIN)) await Linking.openSettings();
    } else if (id === "over") Voice?.openOverlaySettings();
    else if (id === "notes") await PhoneActions?.openNotificationAccess();
    else if (id === "apps") await PhoneActions?.openAgentSettings();
    else Voice?.askUnrestricted();
    refresh();
  }, [refresh]);
  return { steps, allow };
}
