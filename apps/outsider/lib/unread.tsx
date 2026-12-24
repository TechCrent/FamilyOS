import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { AppState } from "react-native";
import { useSession } from "./session";

type Unread = { count: number; refresh: () => void };
const UnreadContext = createContext<Unread>({ count: 0, refresh: () => undefined });

/** Unread notifications, counted once near the root so every bell agrees. Rechecked when the app comes back. */
export function UnreadProvider({ children }: { children: ReactNode }) {
  const { status, call } = useSession();
  const [count, setCount] = useState(0);

  const refresh = useCallback(() => {
    if (status !== "signed-in") {
      setCount(0);
      return;
    }
    call<unknown[]>("/notifications/?unread=true")
      .then((list) => setCount(Array.isArray(list) ? list.length : 0))
      .catch(() => undefined);
  }, [call, status]);

  useEffect(() => {
    refresh();
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "active") refresh();
    });
    return () => sub.remove();
  }, [refresh]);

  const value = useMemo(() => ({ count, refresh }), [count, refresh]);
  return <UnreadContext.Provider value={value}>{children}</UnreadContext.Provider>;
}

export function useUnread() {
  return useContext(UnreadContext);
}
