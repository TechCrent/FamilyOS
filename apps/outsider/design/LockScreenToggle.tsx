import { useEffect, useState } from "react";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Meta, ToggleRow, useToast } from "./ui";

/** Phone notices say only "New notification" on the lock screen unless you switch details on (Batch 12.4). */
export function LockScreenToggle() {
  const { call } = useSession();
  const toast = useToast();
  const prefs = useApi<{ lock_screen_details: boolean }>("/notifications/preferences/");
  const [on, setOn] = useState(false);
  useEffect(() => {
    if (prefs.data) setOn(prefs.data.lock_screen_details);
  }, [prefs.data]);
  if (!prefs.data) return null;

  async function change(next: boolean) {
    setOn(next);
    try {
      await call("/notifications/preferences/", { method: "PATCH", body: JSON.stringify({ lock_screen_details: next }) });
    } catch (err) {
      setOn(!next);
      toast(errorText(err));
    }
  }

  return (
    <>
      <ToggleRow label="Show details on the lock screen" value={on} onChange={(v) => void change(v)} />
      <Meta style={{ marginTop: 6 }}>{on ? "Phone notices show what they're about." : "Phone notices say only “New notification”."}</Meta>
    </>
  );
}
