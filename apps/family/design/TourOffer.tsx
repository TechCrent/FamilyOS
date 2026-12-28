/**
 * "Take a quick look around?": offered once, at first sign-in on this phone and account (an identical copy
 * lives in both apps). Never over first sign-in details, the lock, a set-up, or a link or notice that opened
 * something: it waits for the app's own Home to sit quietly for a moment. Always reachable later from the Tutorial page.
 */
import { useEffect, useRef, useState } from "react";
import * as SecureStore from "expo-secure-store";
import { router, usePathname, useSegments } from "expo-router";
import { useSession } from "@/lib/session";
import { shouldOffer } from "@/lib/tour";
import { AskCard } from "./AskCard";
import { useTour } from "./Tour";

const QUIET_MS = 2500;
const keyFor = (username: string) => `tour.seen.${username.replace(/[^A-Za-z0-9._-]/g, "_")}`;

export function TourOffer({ homePath, wait = false }: { homePath: string; wait?: boolean }) {
  const { status, firstTime, session } = useSession();
  const path = usePathname();
  const segments = useSegments();
  const tour = useTour();
  const [seen, setSeen] = useState<boolean | null>(null);
  const [open, setOpen] = useState(false);
  const username = session?.username;

  useEffect(() => {
    let live = true;
    setSeen(null);
    setOpen(false);
    if (!username) return;
    SecureStore.getItemAsync(keyFor(username)).then((v) => live && setSeen(v === "1")).catch(() => live && setSeen(true));
    return () => { live = false; };
  }, [username]);

  const ready = !wait && seen === false && shouldOffer({
    seen: false, signedIn: status === "signed-in", firstTime, firstSegment: segments[0] as string | undefined, path, homePath, running: tour.running,
  });
  useEffect(() => {
    if (!ready || !username) return;
    const timer = setTimeout(() => {
      setOpen(true);
      setSeen(true);
      void SecureStore.setItemAsync(keyFor(username), "1").catch(() => undefined); // offered once, whatever they answer
    }, QUIET_MS);
    return () => clearTimeout(timer);
  }, [ready, username]);

  // Anything else coming in front (a link, a notice, the lock) takes the offer away.
  const here = useRef(path);
  useEffect(() => {
    if (path !== here.current && open) setOpen(false);
    here.current = path;
  }, [path, open]);

  if (!open || status !== "signed-in") return null;
  return <AskCard title="Take a quick look around?" onYes={() => { setOpen(false); router.push("/tutorial"); }} onNo={() => setOpen(false)} />;
}
