import { useEffect, useState } from "react";
import * as SecureStore from "expo-secure-store";
import { usePathname } from "expo-router";
import { useAlarm } from "@/lib/useAlarm";
import { AskCard } from "./AskCard";

const ASKED = "asked.alarmCover.v1";
const QUIET_MS = 1200;
const PLACES = ["/tasks", "/calendar"];

/** Once, the first time Tasks or the calendar is opened: may a reminder fill the screen? */
export function AlarmAsk({ ready }: { ready: boolean }) {
  const { alarm, allowCover } = useAlarm();
  const here = PLACES.includes(usePathname());
  const [open, setOpen] = useState(false);
  const due = ready && here && Boolean(alarm?.on && !alarm.covers);
  useEffect(() => {
    if (!due) return setOpen(false);
    let live = true;
    const timer = setTimeout(() => void (async () => {
      if ((await SecureStore.getItemAsync(ASKED).catch(() => "1")) || !live) return;
      await SecureStore.setItemAsync(ASKED, "1").catch(() => undefined);
      if (live) setOpen(true);
    })(), QUIET_MS);
    return () => { live = false; clearTimeout(timer); };
  }, [due]);
  if (!open) return null;
  return (
    <AskCard title="Let reminders fill the screen?" text="A reminder then rings over other apps until you answer it." yes="Allow"
      onYes={() => { setOpen(false); allowCover(); }} onNo={() => setOpen(false)} />
  );
}
