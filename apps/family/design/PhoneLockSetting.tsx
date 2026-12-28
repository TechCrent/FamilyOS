import { useCallback, useEffect, useState } from "react";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { checkState, lockSupported, turnOff } from "@/lib/phoneLock";
import { PhoneLockTurnOn } from "./PhoneLockTurnOn";
import { Meta, ToggleRow, useToast } from "./ui";

/** The switch in Me, under sign-in protection. Hidden on a phone with no screen lock. */
export function PhoneLockSetting() {
  const { session, call } = useSession();
  const toast = useToast();
  const [on, setOn] = useState<boolean | null>(null);
  const [asking, setAsking] = useState(false);
  const supported = lockSupported();

  const refresh = useCallback(async () => {
    if (!session || !supported) return; // a phone with no lock, or the web version: nothing to ask
    try {
      const state = await checkState(call, session.username);
      setOn(state.enabled);
    } catch {
      setOn(null);
    }
  }, [call, session, supported]);

  useEffect(() => { void refresh(); }, [refresh]);

  if (!supported && !on) return null;
  if (on === null) return null;

  async function change(next: boolean) {
    if (next) return setAsking(true);
    try {
      if (session) await turnOff(call, session.username);
      setOn(false);
      toast("Phone lock is off.");
    } catch (err) {
      toast(errorText(err));
    }
  }

  return (
    <>
      <ToggleRow label="Sign in with this phone's lock" value={on} onChange={(v) => void change(v)} />
      <Meta style={{ marginTop: 4, marginBottom: 12 }}>{on ? "Your password stays the other way in." : "Use your fingerprint, face or the phone's PIN instead of your password."}</Meta>
      <PhoneLockTurnOn open={asking} onClose={() => setAsking(false)} onDone={() => { setAsking(false); setOn(true); toast("Phone lock is on."); }} />
    </>
  );
}
