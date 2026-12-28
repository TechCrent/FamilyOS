import { useEffect, useRef, useState } from "react";
import * as SecureStore from "expo-secure-store";
import { usePathname } from "expo-router";
import { noticesAllowed, turnNoticesOn } from "@/lib/noticeKinds";
import { useSession } from "@/lib/session";
import { AskCard } from "./AskCard";
import { useToast } from "./ui";

const QUIET_MS = 1200;
const keyFor = (username: string) => `asked.notices.v1.${username.replace(/[^A-Za-z0-9._-]/g, "_")}`;

/**
 * "Turn on notifications?": once on this phone for each account, on Home, after sign-in or the first opening after an
 * update. Not asked where they are already on. `onSettled`: answered or not needed, so the next
 * offer may take its turn. The family app and Family Circle have the same file.
 */
export function NoticesAsk({ homePath, onSettled }: { homePath: string; onSettled: () => void }) {
  const { status, firstTime, session, call } = useSession();
  const path = usePathname();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const settled = useRef(onSettled);
  settled.current = onSettled;
  const username = session?.username;
  const ready = status === "signed-in" && !firstTime && path === homePath && Boolean(username);

  useEffect(() => {
    if (!ready || !username) return;
    let live = true;
    const timer = setTimeout(() => void (async () => {
      try {
        if (await SecureStore.getItemAsync(keyFor(username))) return settled.current();
        const { available } = await call<{ available: boolean }>("/notifications/push-status/");
        if (!available) return settled.current();
        const [allowed, mine] = await Promise.all([noticesAllowed(), call<{ channels_enabled: { push: boolean } }>("/notifications/contacts/")]);
        if (allowed && mine.channels_enabled.push) return settled.current();
        if (!live) return;
        await SecureStore.setItemAsync(keyFor(username), "1").catch(() => undefined); // asked once, whatever they answer
        setOpen(true);
      } catch {
        settled.current(); // offline, or no notices on this phone: asked next time
      }
    })(), QUIET_MS);
    return () => { live = false; clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, username]);

  if (!open || !ready) return null;
  const close = () => { setOpen(false); onSettled(); };
  async function turnOn() {
    close();
    try {
      const answer = await turnNoticesOn(call);
      if (answer === "on") toast("Notifications are on");
    } catch {
      toast("Couldn't turn on notifications. Try again under Me.");
    }
  }
  return <AskCard title="Turn on notifications?" text="You'll be told about new messages and updates even when the app is closed." yes="Turn on" onYes={() => void turnOn()} onNo={close} />;
}
