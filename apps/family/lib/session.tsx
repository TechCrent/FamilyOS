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
import { API_BASE, apiFetch, apiPicture, setSessionProblemHandler } from "./api";
import { whenResumed } from "./paused";
import { clearLink, hasLinkFor, setLink } from "@/modules/familyai-link";
import { getDeviceId } from "./device";
import type { Session } from "./sessionData";
import { clearSession, readSession, writeSession } from "./sessionStore";
import { ON_WEB } from "./onWeb";
import { forgetSessionKey, loadSessionKey } from "./deviceKey";
import { dropPlace, recallPlace } from "./comeBackStore";
import { forgetLoadedData } from "./useApi";
import { moveKept } from "./rename";
import { forgetOffline } from "./offline";
import { useTheme } from "@/design/theme";

export type { Session } from "./sessionData";
export type SessionStatus = "loading" | "signed-out" | "signed-in" | "locked";

/** What the server says about who is signed in. */
type Named = { username?: string; former_usernames?: string[]; first_time?: boolean; two_step_blocked?: boolean };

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
  /** Past the deadline for two-step sign-in: only its set-up opens, until it's finished. */
  twoStepBlocked: boolean;
  twoStepDone: () => void;
  /** Web version only: today's time is used up. */
  timeUp: boolean;
  /** The account's username changed: this phone carries on under the new one. */
  renamed: (info: Named) => Promise<void>;
  signOut: () => Promise<void>;
  unlocked: () => void;
  call: <T>(path: string, init?: RequestInit) => Promise<T>;
  /** A picture from the server, as a data address. */
  picture: (path: string) => Promise<string>;
};

const SessionContext = createContext<SessionContextValue | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const { setAccount } = useTheme();
  const [status, setStatus] = useState<SessionStatus>("loading");
  const [session, setSession] = useState<Session | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [firstTime, setFirstTime] = useState(false);
  const [givenPassword, setGivenPassword] = useState("");
  const [twoStepBlocked, setTwoStepBlocked] = useState(false);
  const [timeUp, setTimeUp] = useState(false);
  const sessionRef = useRef<Session | null>(null);
  sessionRef.current = session;

  const detailsSeen = useCallback(() => {
    setFirstTime(false);
    setGivenPassword("");
  }, []);

  const twoStepDone = useCallback(() => setTwoStepBlocked(false), []);

  const forget = useCallback(
    async (message: string | null) => {
      // Nothing the last person loaded stays in memory, whatever screens are mounted.
      forgetLoadedData();
      setSession(null);
      setAccount(null);
      detailsSeen();
      setTimeUp(false);
      setNotice(message);
      setStatus("signed-out");
      // The FamilyAI app on this phone stops working once the family app is signed out (ADR 0005).
      try { clearLink(); } catch { /* not on this platform */ }
      await clearSession();
      await forgetSessionKey();
      await dropPlace();
      await forgetOffline();
    },
    [setAccount, detailsSeen],
  );

  // Calls from any screen report a locked or ended session here.
  useEffect(() => {
    setSessionProblemHandler((problem) => {
      if (!sessionRef.current) return;
      if (problem === "locked") setStatus("locked");
      else if (problem === "two_step") setTwoStepBlocked(true); // the gate opens the set-up
      else if (problem === "time_up") setTimeUp(true);
      else void forget("Your session ended. Sign in again.");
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
    await writeSession(next);
    sessionRef.current = next;
    setSession(next);
    setAccount(next.username);
  }, [setAccount]);

  // On launch: restore the stored session, then ask the server whether it is still good.
  useEffect(() => {
    let live = true;
    (async () => {
      const stored = await readSession();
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
        if (live) setTwoStepBlocked(Boolean(info?.two_step_blocked));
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
      try { clearLink(); } catch { /* not on this platform */ } // it belonged to the session before this one
      await moveKept(account?.former_usernames, next.username);
      await writeSession(next);
      setSession(next);
      setAccount(next.username);
      setNotice(null);
      setFirstTime(Boolean(account?.first_time));
      setTwoStepBlocked(Boolean(account?.two_step_blocked));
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

  // Back in front after a while: ask the server whether too long has passed without use (the screen may be
  // showing what it loaded before, with nothing to fetch). The check itself is a quiet refresh.
  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) => {
      const current = sessionRef.current;
      if (state !== "active" || !current || status !== "signed-in") return;
      void apiFetch<{ is_locked?: boolean } & Named>("/auth/session/", { token: current.token, familyGroupId: current.familyGroupId })
        .then(async (info) => {
          await renamed(info);
          if (info?.is_locked) setStatus("locked");
          // Only ever on here: finishing the set-up is what turns it off, once the backup codes are saved.
          else if (info?.two_step_blocked) setTwoStepBlocked(true);
        })
        .catch(() => undefined); // a lock or an ended session reaches the handler in apiFetch
    });
    return () => sub.remove();
  }, [status, renamed]);

  // Every phone quietly gets a vault succession key once signed in.
  const quietFor = useRef<string | null>(null);
  useEffect(() => {
    if (ON_WEB || status !== "signed-in" || !session || quietFor.current === session.token) return;
    quietFor.current = session.token;
    void import("./vault/quiet").then((m) => m.ensureQuietKey(session.username, session.token, session.familyGroupId));
  }, [status, session]);

  // The link service the FamilyAI app asks (FamilyAI stage 3; ADR 0005, C2) gets a secret for this session, also
  // while auto-locked: an auto-lock still counts as signed in. The one it has is kept while it works: a new one each
  // time this app opened cut FamilyAI off for a moment. Looked at again on coming back, in case the server refused it
  // meanwhile.
  const linking = useRef<string | null>(null);
  const keepLink = useCallback(async () => {
    if (ON_WEB || !session || linking.current === session.token) return;
    linking.current = session.token;
    try {
      if (hasLinkFor(API_BASE, session.username)) return;
      const res = await apiFetch<{ secret: string }>("/auth/familyai/link-secret/", {
        method: "POST", token: session.token, familyGroupId: session.familyGroupId,
      });
      const device = await getDeviceId();
      if (sessionRef.current?.token !== session.token) return; // signed out meanwhile
      setLink(API_BASE, res.secret, device, session.username);
    } catch {
      // No connection, usually: tried again when the app is next opened.
    } finally {
      if (linking.current === session.token) linking.current = null;
    }
  }, [session]);
  useEffect(() => {
    if (ON_WEB || (status !== "signed-in" && status !== "locked")) return;
    void keepLink();
    const sub = AppState.addEventListener("change", (state) => { if (state === "active") void keepLink(); });
    return () => sub.remove();
  }, [status, keepLink]);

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

  const picture = useCallback((path: string) => {
    const current = sessionRef.current;
    return apiPicture(path, { token: current?.token, familyGroupId: current?.familyGroupId });
  }, []);

  const value = useMemo(
    () => ({ status, session, notice, start, renamed, signOut, unlocked, call, picture, firstTime, givenPassword, detailsSeen, twoStepBlocked, twoStepDone, timeUp }),
    [status, session, notice, start, renamed, signOut, unlocked, call, picture, firstTime, givenPassword, detailsSeen, twoStepBlocked, twoStepDone, timeUp],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession() {
  const value = useContext(SessionContext);
  if (!value) throw new Error("SessionProvider is missing");
  return value;
}
