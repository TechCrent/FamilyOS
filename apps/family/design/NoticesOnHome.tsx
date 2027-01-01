import { useCallback, useEffect, useRef, useState } from "react";
import { Bell } from "lucide-react-native";
import { noticesAllowed, onNoticesOn, turnNoticesOn } from "@/lib/noticeKinds";
import { useSession } from "@/lib/session";
import { useRefocus } from "@/lib/useRefocus";
import { Row, Rows, useToast } from "./ui";

/** On Home while this person's notices are off, on this phone or altogether. It leaves once they are on. */
export function NoticesOnHome() {
  const { call } = useSession();
  const toast = useToast();
  const [off, setOff] = useState(false);
  const inSettings = useRef(false);

  const check = useCallback(async () => {
    try {
      const { available } = await call<{ available: boolean }>("/notifications/push-status/");
      if (!available) return setOff(false);
      const [allowed, mine] = await Promise.all([noticesAllowed(), call<{ channels_enabled: { push: boolean } }>("/notifications/contacts/")]);
      setOff(!(allowed && mine.channels_enabled.push));
    } catch {
      // Offline: left as it was.
    }
  }, [call]);

  useEffect(() => { void check(); return onNoticesOn(() => setOff(false)); }, [check]);

  async function turnOn() {
    try {
      const answer = await turnNoticesOn(call);
      inSettings.current = answer === "settings";
      if (answer === "on") toast("Notices are on");
    } catch {
      toast("Couldn't turn on notices. Try again.");
    }
  }

  useRefocus(() => {
    if (!inSettings.current) return void check();
    // Back from the phone's settings: finished for them if they allowed it there.
    inSettings.current = false;
    void noticesAllowed().then((allowed) => (allowed ? turnOn() : check())).catch(() => undefined);
  });

  if (!off) return null;
  return <Rows><Row icon={Bell} title="Turn on notices" meta="Be told even when the app is closed" onPress={() => void turnOn()} /></Rows>;
}
