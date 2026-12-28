import { useState } from "react";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Meta, ToggleRow, useToast } from "./ui";

const onIPhone = () => /iPhone|iPad/.test(navigator.userAgent);
const canNotify = () => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

function keyBytes(key: string) {
  return Uint8Array.from(atob(key.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
}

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
      if (next) {
        // Asked first, while the press still counts: Safari refuses the question otherwise.
        if ((await Notification.requestPermission()) !== "granted") return toast("Notices aren't allowed. Allow them in the browser's settings.");
        const worker = await navigator.serviceWorker.register("/sw.js");
        await navigator.serviceWorker.ready;
        const old = await worker.pushManager.getSubscription();
        await old?.unsubscribe();
        const made = await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(state.data!.key) });
        await call("/family-web/push/", { method: "POST", body: JSON.stringify({ endpoint: made.endpoint }) });
      } else {
        await call("/family-web/push/", { method: "DELETE" });
        await (await (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription())?.unsubscribe();
      }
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
