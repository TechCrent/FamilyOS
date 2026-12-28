import { useEffect, useState } from "react";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Meta, ToggleRow, useToast } from "./ui";

type Prefs = { lock_screen_details: boolean; show_sender: boolean };

/** What phone notices say: who sent a message (on unless switched off), and what each is about (off unless switched on). */
export function LockScreenToggle() {
  const { call } = useSession();
  const toast = useToast();
  const prefs = useApi<Prefs>("/notifications/preferences/");
  const [now, setNow] = useState<Prefs | null>(null);
  useEffect(() => {
    if (prefs.data) setNow({ lock_screen_details: prefs.data.lock_screen_details, show_sender: prefs.data.show_sender });
  }, [prefs.data]);
  if (!now) return null;

  async function change(what: Partial<Prefs>) {
    const before = now;
    setNow((n) => n && { ...n, ...what });
    try {
      await call("/notifications/preferences/", { method: "PATCH", body: JSON.stringify(what) });
    } catch (err) {
      setNow(before);
      toast(errorText(err));
    }
  }

  return (
    <>
      <ToggleRow label="Show who messaged me" value={now.show_sender} onChange={(v) => void change({ show_sender: v })} />
      <ToggleRow label="Show details on the lock screen" value={now.lock_screen_details} onChange={(v) => void change({ lock_screen_details: v })} style={{ marginTop: 12 }} />
      <Meta style={{ marginTop: 6 }}>{now.lock_screen_details ? "The whole notice shows, even on a locked phone." : "A locked phone shows only what kind of notice it is."}</Meta>
    </>
  );
}
