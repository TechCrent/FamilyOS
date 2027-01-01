/** Family Circle's session: the main app's, kept under its own key. */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { AppState } from "react-native";
import * as SecureStore from "expo-secure-store";
import { router } from "expo-router";
import { apiFetch, setSessionProblemHandler } from "./api";
import { whenResumed } from "./paused";
import { parseStoredSession, type Session } from "./sessionData";
import { dropPlace, recallPlace } from "./comeBackStore";
import { forgetSessionKey, loadSessionKey } from "./deviceKey";
import { forgetLoadedData } from "./useApi";
import { moveKept } from "./rename";
import { useTheme } from "@/design/theme";

export type { Session } from "./sessionData";
export type SessionStatus = "loading" | "signed-out" | "signed-in" | "locked";

/** One key in the phone's secure storage holds the whole session. */
const STORE_KEY = "fos.circle.session.v1";

/** What the server says about who is signed in. */
type Named = { username?: string; former_usernames?: string[]; first_time?: boolean };

type SessionContextValue = {
  status: SessionStatus;
  session: Session | null;
  /** Why the last session ended, shown once on the sign-in screen. */
  notice: string | null;
  start: (session: Session, account?: Named, password?: string) => Promise<void>;
  /** They haven't yet checked their own details: that screen comes before the app. */
  firstTime: boolean;
  /** The password they signed in with, in memory only and only until they've checked their details. */
  givenPassword: string;
  detailsSeen: () => void;
  /** The account's username changed: this phone carries on under the new one. */
  renamed: (info: Named) => Promise<void>;
  signOut: () => Promise<void>;
  unlocked: () => void;
  call: <T>(path: string, init?: RequestInit) => Promise<T>;
};

const SessionContext = createContext<SessionContextValue | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const { setAccount } = useTheme();
  const [status, setStatus] = useState<SessionStatus>("loading");
  const [session, setSession] = useState<Session | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [firstTime, setFirstTime] = useState(false);
  const [givenPassword, setGivenPassword] = useState("");
  const sessionRef = useRef<Session | null>(null);
  sessionRef.current = session;

  const detailsSeen = useCallback(() => {
    setFirstTime(false);
    setGivenPassword("");
  }, []);

  const forget = useCallback(
    async (message: string | null) => {
      // Nothing the last person loaded stays in memory, whatever screens are mounted.
      forgetLoadedData();
      setSession(null);
      setAccount(null);
      detailsSeen();
      setNotice(message);
      setStatus("signed-out");
      await SecureStore.deleteItemAsync(STORE_KEY).catch(() => undefined);
      await forgetSessionKey();
      await dropPlace();
    },
    [setAccount, detailsSeen],
  );

  // Calls from any screen report a locked or ended session here.
  useEffect(() => {
    let lastTwoStep = 0;
    setSessionProblemHandler((problem) => {
      if (!sessionRef.current) return;
      if (problem === "locked") setStatus("locked");
      else if (problem === "two_step") {
        // Several screens may be refused at once; open the setup screen only once.
        if (Date.now() - lastTwoStep > 3000) {
          lastTwoStep = Date.now();
          router.navigate("/two-step");
        }
      } else void forget("Your session ended. Sign in again.");
    });
    return () => setSessionProblemHandler(null);
  }, [forget]);

  /** The same session under the username the server gives, with what the phone kept under the old one. */
  const renamed = useCallback(async (info: Named) => {
    const current = sessionRef.current;
    if (!current || !info?.username || info.username === current.username) return;
    await moveKept([...(info.former_usernames || []), current.username], info.username);
    if (sessionRef.current?.token !== current.token) return; // signed out meanwhile
    const next = { ...current, username: info.username };
    await SecureStore.setItemAsync(STORE_KEY, JSON.stringify({ version: 1, ...next }));
    sessionRef.current = next;
    setSession(next);
    setAccount(next.username);
  }, [setAccount]);

  // On launch: restore the stored session, then ask the server whether it is still good.
  useEffect(() => {
    let live = true;
    (async () => {
      const stored = parseStoredSession(await SecureStore.getItemAsync(STORE_KEY).catch(() => null));
      if (!live) return;
      if (!stored) {
        setStatus("signed-out");
        return;
      }
      sessionRef.current = stored;
      setSession(stored);
      setAccount(stored.username);
      await loadSessionKey();
      await recallPlace(stored.username);
      // Paused (emergency shutdown): stay on the loading screen, signed in, and ask again once it is on.
      for (let again = true; again;) {
      again = false;
      try {
        const info = await apiFetch<{ is_locked?: boolean } & Named>("/auth/session/", {
          token: stored.token,
          familyGroupId: stored.familyGroupId,
        });
        await renamed(info); // changed on another device
        if (live) setFirstTime(Boolean(info?.first_time));
        if (live) setStatus(info?.is_locked ? "locked" : "signed-in");
      } catch (error) {
        const code = (error as { code?: string }).code;
        if (!live) return;
        if (code === "service_paused") {
          await whenResumed();
          again = live;
        } else if (code === "session_idle_locked") setStatus("locked");
        else if (code === "network_error") setStatus("signed-in"); // Offline: screens show their own errors.
        else if (code === "authentication_failed" || code === "not_authenticated") void forget("Your session ended. Sign in again.");
        else setStatus("signed-in");
      }
      }
    })();
    return () => {
      live = false;
    };
  }, [forget, setAccount, renamed]);

  const start = useCallback(
    async (next: Session, account?: Named, password?: string) => {
      await moveKept(account?.former_usernames, next.username);
      await SecureStore.setItemAsync(STORE_KEY, JSON.stringify({ version: 1, ...next }));
      setSession(next);
      setAccount(next.username);
      setNotice(null);
      setFirstTime(Boolean(account?.first_time));
      setGivenPassword(account?.first_time ? password || "" : "");
      setStatus("signed-in");
    },
    [setAccount],
  );

  const signOut = useCallback(async () => {
    const current = sessionRef.current;
    if (current) {
      // The local sign-out happens even if the server can't be reached.
      await apiFetch("/auth/logout/", { method: "POST", token: current.token }).catch(() => undefined);
    }
    await forget(null);
  }, [forget]);

  const unlocked = useCallback(() => setStatus("signed-in"), []);

  // Once a minute while the app is open: use without a request (writing something long) keeps it open, and a screen left
  // open without use locks on time.
  useEffect(() => {
    if (status !== "signed-in") return;
    const tick = setInterval(() => {
      const current = sessionRef.current;
      if (AppState.currentState !== "active" || !current) return;
      void apiFetch<{ is_locked?: boolean }>("/auth/session/", { token: current.token, familyGroupId: current.familyGroupId })
        .then((info) => { if (info?.is_locked) setStatus("locked"); })
        .catch(() => undefined); // an ended session reaches the handler in apiFetch
    }, 60_000);
    return () => clearInterval(tick);
  }, [status]);

  const call = useCallback(<T,>(path: string, init: RequestInit = {}) => {
    const current = sessionRef.current;
    return apiFetch<T>(path, { ...init, token: current?.token, familyGroupId: current?.familyGroupId });
  }, []);

  const value = useMemo(
    () => ({ status, session, notice, start, renamed, signOut, unlocked, call, firstTime, givenPassword, detailsSeen }),
    [status, session, notice, start, renamed, signOut, unlocked, call, firstTime, givenPassword, detailsSeen],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession() {
  const value = useContext(SessionContext);
  if (!value) throw new Error("SessionProvider is missing");
  return value;
}
