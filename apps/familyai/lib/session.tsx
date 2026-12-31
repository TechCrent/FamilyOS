import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { AppState } from "react-native";
import * as SecureStore from "expo-secure-store";
import { FamilyLink } from "@/modules/family-link";

/** Whether this phone's lock (fingerprint, face or PIN) can unlock FamilyAI. Not every phone has a fingerprint,
 * or any screen lock: then the person's password is used instead. */
export function phoneLockUsable(): boolean {
  try {
    return Boolean(FamilyLink?.canUseLock());
  } catch {
    return false;
  }
}
import { apiFetch, apiPicture, CHECK_NEEDED, isSignInProblem, setApiBase, setSessionProblemHandler } from "./api";
import { afterLock } from "./lockNeeded";
import { subscribePaused } from "./paused";
import { bindSessionKey, forgetSessionKey, loadSessionKey, newSessionKey } from "./deviceKey";
import { clearCallPrefs } from "./callsPhone";
import { clearAppPrefs } from "./useAppsPhone";
import { clearRoutes } from "./routesPhone";
import { clearWakePrefs } from "./wake";
import { clearTextPrefs } from "./textsPhone";
import { clearNotificationPrefs } from "./notificationsPhone";
import { unregisterPush } from "./pushStore";
import { forgetTourSeen } from "./tourOffer";

/**
 * FamilyAI works only alongside the family app on this phone, signed in (an auto-lock counts) (ADR 0005). Once linked it keeps working with no time limit, but it keeps checking: every 5 minutes while
 * open and whenever it comes back to the screen, it asks the family app for a fresh code and shows it to the
 * server. Family app gone or signed out: FamilyAI stops.
 */
export type Status =
  | "checking"
  | "two-step" // past the deadline for two-step sign-in
  | "no-family-app" // not installed (or not ours)
  | "family-signed-out"
  | "unlinked" // the person unlinked it here; it waits until they link again
  | "problem" // couldn't reach the family app or the server
  | "locked"
  | "ready";

type Stored = { token: string; sessionId: string; familyGroupId: string | null; apiBase: string };
type Ctx = {
  status: Status;
  problem: string | null;
  call: <T>(path: string, init?: RequestInit) => Promise<T>;
  /** A picture from the server, as a data address. */
  picture: (path: string) => Promise<string>;
  recheck: () => Promise<void>;
  unlockWithFingerprint: () => Promise<void>;
  unlockWithPassword: (password: string) => Promise<void>;
  /** Show the password screen (a phone with no screen lock, when an answer needs FamilyAI unlocked). */
  askPassword: () => void;
  /** Starts something that may read private things: asks for the phone's lock first if the server wants it (C91). */
  whenUnlocked: <T>(run: () => Promise<T>) => Promise<T>;
  /** `purpose`: "unlock", or `confirm:<card id>:<card fingerprint>` (the server checks the same words). */
  fingerprintSignature: (title: string, purpose?: string, details?: string) => Promise<string>;
  /** For a download made outside `call` (the app's own update). */
  access: () => { token?: string | null; familyGroupId?: string | null };
  unlink: () => Promise<void>;
  linkAgain: () => Promise<void>;
};

const STORE = "familyai.session.v1";
const UNLINKED = "familyai.unlinked";
const CHECK_EVERY_MS = 5 * 60 * 1000;
const ASK_AGAIN_MS = 1_500;
const SessionContext = createContext<Ctx | null>(null);

/** Ask the family app; a "signed out" is asked once more, because while it is starting it may be between two links. */
async function askFamily(what: "status" | "code") {
  const first = await FamilyLink!.ask(what);
  if (!first.installed || first.error || first.signed_in !== false) return first;
  await new Promise((done) => setTimeout(done, ASK_AGAIN_MS));
  return FamilyLink!.ask(what);
}

async function readStored(): Promise<Stored | null> {
  const raw = await SecureStore.getItemAsync(STORE).catch(() => null);
  try {
    return raw ? (JSON.parse(raw) as Stored) : null;
  } catch {
    return null;
  }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>("checking");
  const [problem, setProblem] = useState<string | null>(null);
  const stored = useRef<Stored | null>(null);
  const busy = useRef<Promise<void> | null>(null);

  const forget = useCallback(async () => {
    const s = stored.current;
    stored.current = null;
    // Ends only this FamilyAI session (signing out would also clear the person's searches in the family app).
    if (s) await apiFetch("/auth/familyai/linked/", { method: "DELETE", token: s.token }).catch(() => undefined);
    await SecureStore.deleteItemAsync(STORE).catch(() => undefined);
    await forgetSessionKey();
    await clearTextPrefs();
    await clearNotificationPrefs();
    await clearCallPrefs();
    await clearAppPrefs();
    await clearRoutes();
    await clearWakePrefs();
    await forgetTourSeen();
  }, []);

  const link = useCallback(async (code: string, deviceId: string, apiBase: string) => {
    // A fresh fingerprint key for each link: the old one goes with the old session.
    await FamilyLink!.deleteUnlockKey().catch(() => undefined);
    const unlockKey = await FamilyLink!.unlockKey();
    const proofKey = await newSessionKey();
    const res = await apiFetch<{ token: string; session_id: string; family_group_id: string | null }>(
      "/auth/familyai/link/",
      { method: "POST", body: JSON.stringify({ code, device_fingerprint: deviceId, proof_key: proofKey, ...(unlockKey ? { unlock_key: unlockKey } : {}) }) },
    );
    await bindSessionKey(res.session_id);
    const next = { token: res.token, sessionId: res.session_id, familyGroupId: res.family_group_id, apiBase };
    await SecureStore.setItemAsync(STORE, JSON.stringify(next));
    stored.current = next;
  }, []);

  const lockState = useCallback(async () => {
    const s = stored.current!;
    const info = await apiFetch<{ is_locked?: boolean; two_step_blocked?: boolean }>("/auth/session/", { token: s.token, familyGroupId: s.familyGroupId });
    setStatus(info?.is_locked ? "locked" : info?.two_step_blocked ? "two-step" : "ready");
  }, []);

  const verify = useCallback(async () => {
    if (!FamilyLink) {
      setStatus("no-family-app");
      return;
    }
    if ((await SecureStore.getItemAsync(UNLINKED).catch(() => null)) === "1") {
      await forget();
      setStatus("unlinked");
      return;
    }
    stored.current ??= await readStored();
    if (stored.current) {
      setApiBase(stored.current.apiBase);
      await loadSessionKey();
    }
    const here = await askFamily("status");
    if (!here.installed || here.error === "not_allowed") {
      await forget();
      setStatus("no-family-app");
      return;
    }
    if (here.error) {
      // The family app couldn't answer just now: never a reason to end the link.
      setProblem("FamilyAI couldn't check the family app. Try again.");
      if (!stored.current) setStatus("problem");
      return;
    }
    if (here.signed_in === false) {
      await forget();
      setStatus("family-signed-out");
      return;
    }
    const fresh = await askFamily("code");
    if (!fresh.error && fresh.signed_in === false) {
      await forget();
      setStatus("family-signed-out");
      return;
    }
    if (fresh.error || !fresh.code || !fresh.device_id || !fresh.api_base) {
      // Usually no connection. Keep going if already linked; the server refuses after 30 minutes without a check.
      setProblem("FamilyAI couldn't reach the family app's server. Check your connection.");
      if (!stored.current) setStatus("problem");
      return;
    }
    setProblem(null);
    setApiBase(fresh.api_base);
    if (stored.current) {
      try {
        await apiFetch("/auth/familyai/check/", {
          method: "POST", token: stored.current.token, familyGroupId: stored.current.familyGroupId,
          body: JSON.stringify({ code: fresh.code }),
        });
        await lockState();
        return;
      } catch (err) {
        const refused = (e: unknown) => [401, 403].includes((e as { status?: number }).status ?? 0);
        // A slow network can make a signed request arrive late and be refused, so a refusal is checked once more
        // with a fresh request before the link is treated as ended.
        let ended = refused(err);
        if (ended) {
          ended = await apiFetch("/auth/session/", { token: stored.current.token, familyGroupId: stored.current.familyGroupId })
            .then(() => false, (again) => refused(again));
        }
        if (!ended) {
          // No connection, a timeout or a server fault: keep the link. Only the server's refusal ends it.
          setProblem("FamilyAI couldn't reach the server. Check your connection.");
          await lockState().catch(() => undefined);
          return;
        }
        // The server refused the old link (a new sign-in in the family app, say): link again with a new code.
        await forget();
        const again = await askFamily("code");
        if (!again.code || !again.device_id || !again.api_base) {
          if (!again.error && again.signed_in === false) {
            setStatus("family-signed-out");
          } else {
            setProblem("FamilyAI couldn't reach the family app's server. Check your connection.");
            setStatus("problem");
          }
          return;
        }
        await link(again.code, again.device_id, again.api_base);
        await lockState();
        return;
      }
    }
    await link(fresh.code, fresh.device_id, fresh.api_base);
    await lockState();
  }, [forget, link, lockState]);

  const recheck = useCallback(async () => {
    busy.current ??= verify()
      .catch(() => {
        setProblem("Something went wrong while checking the family app. Try again.");
        setStatus((s) => (s === "checking" ? "problem" : s));
      })
      .finally(() => {
        busy.current = null;
      });
    return busy.current;
  }, [verify]);

  // On launch, every 5 minutes while open, and whenever the app comes back.
  useEffect(() => {
    void recheck();
    const timer = setInterval(() => void recheck(), CHECK_EVERY_MS);
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "active") void recheck();
    });
    return () => {
      clearInterval(timer);
      sub.remove();
    };
  }, [recheck]);

  // Back on after a pause: look again at once, so a check that failed meanwhile doesn't linger.
  useEffect(() => subscribePaused((paused) => { if (!paused) void recheck(); }), [recheck]);

  useEffect(() => {
    setSessionProblemHandler((p) => {
      if (p === "locked") setStatus("locked");
      else if (p === "two_step") setStatus("two-step");
      else void recheck(); // "ended" or "check": ask the family app again
    });
    return () => setSessionProblemHandler(null);
  }, [recheck]);

  const call = useCallback(async <T,>(path: string, init: RequestInit = {}) => {
    const send = () => {
      const s = stored.current;
      return apiFetch<T>(path, { ...init, token: s?.token, familyGroupId: s?.familyGroupId });
    };
    // Linking again right now: wait for the new link instead of asking without one.
    if (!stored.current && busy.current) await busy.current;
    const token = stored.current?.token;
    try {
      return await send();
    } catch (err) {
      // The link needs checking, or has just been replaced: look at it, then ask once more.
      if (!isSignInProblem(err)) throw err;
      await recheck();
      if (!stored.current) throw err;
      // A change is sent again only when it can't have been done the first time: a check was due, or the link is new.
      const reading = (init.method || "GET").toUpperCase() === "GET";
      if (!reading && (err as { code?: string }).code !== CHECK_NEEDED && stored.current.token === token) throw err;
      return send();
    }
  }, [recheck]);

  const access = useCallback(() => ({ token: stored.current?.token, familyGroupId: stored.current?.familyGroupId }), []);

  const picture = useCallback(async (path: string) => {
    if (!stored.current && busy.current) await busy.current;
    const s = stored.current;
    return apiPicture(path, { token: s?.token, familyGroupId: s?.familyGroupId });
  }, []);

  const fingerprintSignature = useCallback(async (title: string, purpose = "unlock", details = "") => {
    const s = stored.current;
    if (!s || !FamilyLink) throw new Error("FamilyAI isn't linked.");
    const { challenge } = await call<{ challenge: string }>("/auth/familyai/challenge/", { method: "POST" });
    return FamilyLink.sign(`familyai-${purpose}\n${s.sessionId}\n${challenge}`, title, details);
  }, [call]);

  const unlockWithFingerprint = useCallback(async () => {
    const signature = await fingerprintSignature("Unlock FamilyAI");
    await call("/auth/familyai/unlock/", { method: "POST", body: JSON.stringify({ signature }) });
    setStatus("ready");
  }, [call, fingerprintSignature]);

  const unlockWithPassword = useCallback(async (password: string) => {
    await call("/auth/reauthenticate/", { method: "POST", body: JSON.stringify({ password }) });
    setStatus("ready");
  }, [call]);

  const askPassword = useCallback(() => setStatus("locked"), []);

  const whenUnlocked = useCallback(<T,>(run: () => Promise<T>) => afterLock(run, async () => {
    if (!phoneLockUsable()) {
      askPassword();
      return false;
    }
    await unlockWithFingerprint();
    return true;
  }), [askPassword, unlockWithFingerprint]);

  const unlink = useCallback(async () => {
    await SecureStore.setItemAsync(UNLINKED, "1");
    await unregisterPush(call); // while the session still works
    await call("/auth/familyai/linked/", { method: "DELETE" }).catch(() => undefined);
    await forget();
    await FamilyLink?.deleteUnlockKey().catch(() => undefined);
    setStatus("unlinked");
  }, [call, forget]);

  const linkAgain = useCallback(async () => {
    await SecureStore.deleteItemAsync(UNLINKED).catch(() => undefined);
    setStatus("checking");
    await recheck();
  }, [recheck]);

  const value = useMemo(
    () => ({ status, problem, call, picture, recheck, unlockWithFingerprint, unlockWithPassword, askPassword, whenUnlocked, fingerprintSignature, unlink, linkAgain, access }),
    [status, problem, call, picture, recheck, unlockWithFingerprint, unlockWithPassword, askPassword, whenUnlocked, fingerprintSignature, unlink, linkAgain, access],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession() {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used inside SessionProvider");
  return ctx;
}
