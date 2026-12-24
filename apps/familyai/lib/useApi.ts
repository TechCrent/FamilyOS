import { useCallback, useEffect, useRef, useState } from "react";
import { loadError } from "./api";
import { subscribePaused } from "./paused";
import { useSession } from "./session";

/** Load one thing from the server for a screen; `path` null means "not now". */
export function useApi<T>(path: string | null) {
  const { call, status } = useSession();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(Boolean(path));
  const live = useRef(true);

  const reload = useCallback(async () => {
    if (!path || status !== "ready") return;
    setLoading(true);
    try {
      const value = await call<T>(path);
      if (live.current) {
        setData(value);
        setError(null);
      }
    } catch (err) {
      if (live.current) setError(loadError(err));
    } finally {
      if (live.current) setLoading(false);
    }
  }, [call, path, status]);

  useEffect(() => {
    live.current = true;
    void reload();
    return () => {
      live.current = false;
    };
  }, [reload]);

  // Whatever failed while the server was paused loads again by itself once it is on.
  const failed = useRef(false);
  failed.current = error !== null;
  useEffect(() => subscribePaused((paused) => {
    if (!paused && failed.current) void reload();
  }), [reload]);

  return { data, error, loading, reload, refresh: reload };
}
