import { useCallback, useState } from "react";
import { AppState, Platform } from "react-native";
import { useFocusEffect } from "expo-router";
import { BellRing, CircleArrowUp, Maximize2 } from "lucide-react-native";
import { AppUpdater } from "@/modules/app-updater";
import { ReminderAlarm } from "@/modules/reminder-alarm";
import { errorText } from "@/lib/api";
import { noticesAllowed, turnNoticesOn } from "@/lib/noticeKinds";
import { useSession } from "@/lib/session";
import { Row, Rows, SectionHead, useToast } from "./ui";

type Off = { notices: boolean; cover: boolean; install: boolean };

/** What Android still holds back from this app, in one list; nothing when all of it is allowed. */
export function PhoneAccess() {
  const { call } = useSession();
  const toast = useToast();
  const [off, setOff] = useState<Off | null>(null);
  const look = useCallback(async () => {
    const alarm = ReminderAlarm?.settings();
    setOff({
      notices: !(await noticesAllowed().catch(() => true)),
      cover: Boolean(alarm?.on && !alarm.covers),
      install: Boolean(AppUpdater && !AppUpdater.canInstall()),
    });
  }, []);
  useFocusEffect(useCallback(() => {
    if (Platform.OS !== "android") return;
    void look();
    const sub = AppState.addEventListener("change", (s) => { if (s === "active") void look(); });
    return () => sub.remove();
  }, [look]));
  if (!off || !(off.notices || off.cover || off.install)) return null;
  // A server that sends no phone notices can't register the phone, but reminders still ring once Android allows them.
  const allowNotices = () => turnNoticesOn(call)
    .catch(async (err) => { if (!(await noticesAllowed().catch(() => false))) toast(errorText(err)); })
    .finally(() => void look());
  return (
    <>
      <SectionHead title="Not allowed yet on this phone" />
      <Rows>
        {off.notices ? <Row icon={BellRing} title="Notifications" meta="Tap to allow" onPress={() => void allowNotices()} /> : null}
        {off.cover ? <Row icon={Maximize2} title="Reminders over other apps" meta="Tap to allow" onPress={() => ReminderAlarm?.allowCover()} /> : null}
        {off.install ? <Row icon={CircleArrowUp} title="Installing updates" meta="Tap to allow" onPress={() => AppUpdater?.allowInstalls()} /> : null}
      </Rows>
    </>
  );
}
