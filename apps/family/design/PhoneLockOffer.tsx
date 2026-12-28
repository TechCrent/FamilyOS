import { useEffect, useState } from "react";
import { useSession } from "@/lib/session";
import { clearLockOffer, peekLockOffer } from "@/lib/lockOffer";
import { lockSupported, markOffered, savedLocks, wasOffered } from "@/lib/phoneLock";
import { entryFor, shouldOffer } from "@/lib/phoneLockLogic";
import { PhoneLockTurnOn } from "./PhoneLockTurnOn";
import { useToast } from "./ui";

/** Once, after a password sign-in on a phone with a screen lock: "Sign in with your phone's lock next time?" */
export function PhoneLockOffer() {
  const { status, firstTime, twoStepBlocked, session } = useSession();
  const toast = useToast();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const username = peekLockOffer();
    if (!username || !session || session.username !== username || open) return;
    let live = true;
    (async () => {
      const [offered, saved] = await Promise.all([wasOffered(username), savedLocks()]);
      if (!live) return;
      const ok = shouldOffer({
        pending: true, supported: lockSupported(), hasLocalLock: Boolean(entryFor(saved, username)), alreadyOffered: offered,
        signedIn: status === "signed-in", firstTime, twoStepBlocked,
      });
      if (!ok) {
        // Settled for good only when something other than waiting ruled it out.
        if (status === "signed-in" && !firstTime && !twoStepBlocked) clearLockOffer();
        return;
      }
      clearLockOffer();
      await markOffered(username); // asked once, whatever the answer
      if (live) setOpen(true);
    })();
    return () => { live = false; };
  }, [status, firstTime, twoStepBlocked, session, open]);

  return (
    <PhoneLockTurnOn open={open} offer onClose={() => setOpen(false)} onDone={() => { setOpen(false); toast("Phone lock is on."); }} />
  );
}
