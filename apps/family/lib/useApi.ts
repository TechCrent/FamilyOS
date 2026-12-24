import { useCallback, useEffect, useRef, useState } from "react";
import { errorText, isForbidden } from "./api";
import { subscribePaused } from "./paused";
import { useSession } from "./session";
import { loadOffline, saveOffline } from "./offline";

export type Load<T> = {
  data: T | undefined;
  /** The path the data was loaded from (it stays on screen while a new path loads). */
  dataPath: string | null;
  /** First load in progress: show a skeleton. */
  loading: boolean;
  /** Pull-to-refresh in progress. */
  refreshing: boolean;
  error: string | null;
  /** The server refused: this person may not see it, so the section stays hidden. */
  forbidden: boolean;
  refresh: () => Promise<void>;
  /** Reload without a spinner, e.g. when a screen comes back into view. */
  reload: () => Promise<void>;
  /** Shown from the phone's offline copy, saved at this time (Batch 13.4); null when live. */
  offlineAt: string | null;
};

/**
 * What screens loaded, kept in memory while the app runs:
 * a screen opened again shows its last answer at once and refreshes quietly behind it.
 * Keyed by person and family, never written to the phone, and emptied on sign-out.
 */
const remembered = new Map<string, unknown>();
/** Requests already on their way, so two screens asking for the same thing share one. */
const inFlight = new Map<string, Promise<unknown>>();
/** The newest request started for each key: only its answer is remembered, so a late older one can't win. */
const newest = new Map<string, number>();
let requests = 0;
/** Bumped on sign-out, so an answer still on its way for the last person is never kept. */
let generation = 0;
const MAX_REMEMBERED = 200;

export function forgetLoadedData() {
  remembered.clear();
  inFlight.clear();
  newest.clear();
  generation += 1;
}

function keep(key: string, value: unknown) {
  if (remembered.size >= MAX_REMEMBERED && !remembered.has(key)) {
    const oldest = remembered.keys().next().value;
    if (oldest !== undefined) remembered.delete(oldest);
  }
  remembered.delete(key);
  remembered.set(key, value);
}

/**
 * Load one path with the session's token and family. Every screen gets the same
 * loading, error, refused and refresh states. Pass null to wait (e.g. for an id).
 */
export function useApi<T>(path: string | null, options: { offline?: boolean } = {}): Load<T> {
  const offline = Boolean(options.offline);
  const { call, session } = useSession();
  const key = session && path ? `${session.username}|${session.familyGroupId || ""}|${path}` : null;
  const seen = key !== null && remembered.has(key);
  const [data, setData] = useState<T | undefined>(seen ? (remembered.get(key!) as T) : undefined);
  const [dataPath, setDataPath] = useState<string | null>(seen ? path : null);
  const [loading, setLoading] = useState(Boolean(path) && !seen);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);
  const [offlineAt, setOfflineAt] = useState<string | null>(null);
  const latest = useRef(0);

  // Signed out: nothing of the last person stays in memory.
  useEffect(() => {
    if (!session) forgetLoadedData();
  }, [session]);

  const run = useCallback(
    async (mode: "load" | "refresh" | "silent") => {
      if (!path || !key) return;
      const ticket = ++latest.current;
      if (mode === "refresh") setRefreshing(true);
      else if (mode === "load") {
        if (remembered.has(key)) {
          // Show what we had straight away; the fresh answer replaces it when it comes.
          setData(remembered.get(key) as T);
          setDataPath(path);
          setLoading(false);
        } else {
          setLoading(true);
        }
      }
      try {
        // Only a first load joins a request already on its way. A refresh or a reload (e.g. after
        // a save) always asks again, so it never gets an answer computed before the change.
        let pending = mode === "load" ? (inFlight.get(key) as Promise<T> | undefined) : undefined;
        let mine = newest.get(key) ?? 0;
        if (!pending) {
          mine = ++requests;
          newest.set(key, mine);
          pending = call<T>(path);
          inFlight.set(key, pending);
          const sent = pending;
          sent.finally(() => {
            if (inFlight.get(key) === sent) inFlight.delete(key);
          }).catch(() => undefined);
        }
        const asked = generation;
        const result = await pending;
        if (asked === generation && newest.get(key) === mine) keep(key, result);
        if (offline && session) saveOffline(session.username, path, result);
        if (ticket !== latest.current) return;
        setData(result);
        setDataPath(path);
        setError(null);
        setForbidden(false);
        setOfflineAt(null);
      } catch (failure) {
        // No connection: show the last copy this phone kept, marked as offline. Read-only.
        if (offline && session && (failure as { code?: string } | null)?.code === "network_error") {
          const kept = await loadOffline(session.username, path);
          if (kept && ticket === latest.current) {
            setData(kept.value as T);
            setDataPath(path);
            setError(null);
            setOfflineAt(kept.at);
            return;
          }
        }
        if (isForbidden(failure)) remembered.delete(key);
        if (ticket !== latest.current) return;
        if (isForbidden(failure)) setForbidden(true);
        else setError(errorText(failure));
      } finally {
        if (ticket === latest.current) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [call, path, key, offline, session],
  );

  useEffect(() => {
    if (session) void run("load");
  }, [run, session]);

  // Whatever failed while the server was paused loads again by itself once it is on (nothing was cleared).
  const failed = useRef(false);
  failed.current = error !== null;
  useEffect(() => subscribePaused((isPaused) => {
    if (!isPaused && failed.current) void run("silent");
  }), [run]);

  const refresh = useCallback(() => run("refresh"), [run]);
  const reload = useCallback(() => run("silent"), [run]);
  return { data, dataPath, loading, refreshing, error, forbidden, refresh, reload, offlineAt };
}
