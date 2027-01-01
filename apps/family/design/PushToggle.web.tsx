import { useState } from "react";
import { errorText } from "@/lib/api";
import { canNotify, onIPhone, turnBrowserNoticesOff, turnBrowserNoticesOn } from "@/lib/browserNotices.web";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Meta, ToggleRow, useToast } from "./ui";

/** Notices from this browser. They only ever say "You have a new notice". */
export function PushToggle() {
  const { call } = useSession();
  const toast = useToast();
  const state = useApi<{ key: string; on: boolean }>("/family-web/push/");
  const [changed, setChanged] = useState<boolean | null>(null);
  if (!state.data) return null;
  const on = changed ?? state.data.on;

  if (!state.data.key || !canNotify()) {
    return (
      <>
        <ToggleRow label="Notices from this browser" value={false} onChange={() => undefined} disabled />
        <Meta style={{ marginTop: 6 }}>
          {state.data.key && onIPhone() ? "Tap Share, then Add to Home Screen. Open it from there and switch this on." : "Not available in this browser. Notices wait for you in the app."}
        </Meta>
      </>
    );
  }

  async function change(next: boolean) {
    try {
      if (!next) await turnBrowserNoticesOff(call);
      else if (!(await turnBrowserNoticesOn(call, state.data!.key))) return toast("Notices aren't allowed. Allow them in the browser's settings.");
      setChanged(next);
    } catch (err) {
      toast(err instanceof DOMException ? "This browser couldn't switch notices on." : errorText(err));
    }
  }

  return (
    <>
      <ToggleRow label="Notices from this browser" value={on} onChange={(v) => void change(v)} />
      <Meta style={{ marginTop: 6 }}>{on ? "It says only that you have a new notice." : "Notices wait for you in the app."}</Meta>
    </>
  );
}
