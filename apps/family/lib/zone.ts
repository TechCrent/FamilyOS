import { useEffect } from "react";
import { AppState } from "react-native";
import { useSession } from "./session";

/** Tells the server the time zone this phone is in, once and again when it changes, so times are the person's own. */
export function useZoneKeeper() {
  const { status, call } = useSession();
  useEffect(() => {
    if (status !== "signed-in") return;
    let told = "";
    const tell = async () => {
      const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
      if (!zone || zone === told) return;
      try {
        await call("/notifications/preferences/", { method: "PATCH", body: JSON.stringify({ timezone: zone }) });
        told = zone;
      } catch {
        // Not reached: told again the next time the app comes to the front.
      }
    };
    void tell();
    const sub = AppState.addEventListener("change", (s) => { if (s === "active") void tell(); });
    return () => sub.remove();
  }, [status, call]);
}
