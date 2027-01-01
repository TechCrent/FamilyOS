import { useEffect, useRef } from "react";
import * as SecureStore from "expo-secure-store";
import { usePathname } from "expo-router";
import { askPhoneForNotices, noticesAllowed } from "@/lib/noticeKinds";
import { useSession } from "@/lib/session";

const QUIET_MS = 1200;
const keyFor = (username: string) => `asked.notices.v2.${username.replace(/[^A-Za-z0-9._-]/g, "_")}`;

/**
 * Notices are on by default. A phone still has to allow them, so its own question comes up by itself
 * on Home, once on this phone for each account, after sign-in or the first opening after an update. Not for someone who
 * switched notices off. `onSettled`: answered or not needed, so the next offer may take its turn. The family app and
 * Family Circle have the same file.
 */
export function NoticesAsk({ homePath, onSettled }: { homePath: string; onSettled: () => void }) {
  const { status, firstTime, session, call } = useSession();
  const path = usePathname();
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
        if (allowed || !mine.channels_enabled.push) return settled.current();
        if (!live) return;
        await SecureStore.setItemAsync(keyFor(username), "1").catch(() => undefined); // asked once, whatever they answer
        await askPhoneForNotices(call);
      } catch {
        // Offline, or no notices on this phone: Home still offers it.
      }
      settled.current();
    })(), QUIET_MS);
    return () => { live = false; clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, username]);

  return null;
}
