import { useEffect, useState } from "react";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { Meta, ToggleRow, useToast } from "./ui";

/**
 * Phone notifications (Batch 9.1). Until push is set up on the server they show as "Coming soon" and
 * nothing is asked of the phone. Once it is, switching on asks for permission and registers this phone;
 * what shows on the lock screen still follows the switch below it.
 */
export function PushToggle() {
  const { call } = useSession();
  const toast = useToast();
  const status = useApi<{ available: boolean }>("/notifications/push-status/");
  const contacts = useApi<{ channels_enabled: { push: boolean } }>(status.data?.available ? "/notifications/contacts/" : null);
  const [on, setOn] = useState(false);
  useEffect(() => {
    if (contacts.data) setOn(Boolean(contacts.data.channels_enabled.push));
  }, [contacts.data]);
  if (!status.data) return null;

  if (!status.data.available) {
    return (
      <>
        <ToggleRow label="Phone notifications" value={false} onChange={() => undefined} disabled />
        <Meta style={{ marginTop: 6 }}>Coming soon. Until then, notices wait for you in the app.</Meta>
      </>
    );
  }

  async function change(next: boolean) {
    try {
      if (next) {
        // Loaded only here: the module needs the phone's push set-up, which "Coming soon" phones don't have.
        const Notifications = await import("expo-notifications");
        const asked = await Notifications.requestPermissionsAsync();
        if (!asked.granted) return toast("Notifications aren't allowed. Allow them in the phone's settings.");
        const { data: token } = await Notifications.getExpoPushTokenAsync();
        await call("/notifications/contacts/", { method: "POST", body: JSON.stringify({ kind: "push", token }) });
      }
      await call("/notifications/preferences/", { method: "PATCH", body: JSON.stringify({ channels_enabled: { push: next } }) });
      setOn(next);
    } catch (err) {
      toast(errorText(err, "Couldn't change phone notifications. Try again."));
    }
  }

  return (
    <>
      <ToggleRow label="Phone notifications" value={on} onChange={(v) => void change(v)} />
      <Meta style={{ marginTop: 6 }}>{on ? "This phone shows notices as they arrive." : "Notices wait for you in the app."}</Meta>
    </>
  );
}
