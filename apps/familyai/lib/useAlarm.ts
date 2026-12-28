import { useCallback, useEffect, useState } from "react";
import { AppState } from "react-native";
import { ReminderAlarm, type AlarmSettings } from "@/modules/reminder-alarm";

/** This phone's own alarm settings; null where it can't ring. Read again on return, as Android's page changes one. */
export function useAlarm() {
  const [alarm, setAlarm] = useState<AlarmSettings | null>(() => ReminderAlarm?.settings() ?? null);
  useEffect(() => {
    const sub = AppState.addEventListener("change", (s) => { if (s === "active" && ReminderAlarm) setAlarm(ReminderAlarm.settings()); });
    return () => sub.remove();
  }, []);
  const turn = useCallback((on: boolean) => { if (ReminderAlarm) setAlarm(ReminderAlarm.turn(on)); }, []);
  const chooseSound = useCallback(async () => { if (ReminderAlarm) setAlarm(await ReminderAlarm.chooseSound()); }, []);
  const allowCover = useCallback(() => ReminderAlarm?.allowCover(), []);
  return { alarm, turn, chooseSound, allowCover };
}
