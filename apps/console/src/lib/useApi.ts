"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "./api";
import { plainError } from "./plainError";
import { getFamilyGroupId, getToken } from "./session";

export type ApiFailure = Error & { code?: string; status?: number; details?: unknown };

/** Token and family header for a call. Read at call time, never cached in state. */
export function apiContext() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}

/** Typed shortcut around apiFetch that always sends the session headers. */
export function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  return apiFetch<T>(path, { ...init, ...apiContext() });
}

export function apiPost<T>(path: string, body?: unknown, method: "POST" | "PATCH" | "PUT" | "DELETE" = "POST"): Promise<T> {
  return api<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });
}

export function errorMessage(error: unknown, fallback = "Something went wrong"): string {
  return plainError(error, fallback);
}

/** True when the server refused the caller, as opposed to failing. Sections may hide on this. */
export function isForbidden(error: unknown): boolean {
  const status = (error as ApiFailure | null)?.status;
  return status === 403 || status === 404;
}

export type Resource<T> = {
  data: T | undefined;
  error: ApiFailure | null;
  /** True until the first answer for this path arrives, and again during a reload. */
  loading: boolean;
  /** Fetch again. The current data stays on screen until the new data arrives. */
  reload: () => Promise<void>;
  setData: (update: T | ((current: T | undefined) => T)) => void;
};

type Loaded<T> = { key: string | null; data: T | undefined; error: ApiFailure | null };

/**
 * Load one endpoint. Pass `null` to skip loading (for example until an id is chosen).
 * Failures are returned in `error`; nothing is swallowed.
 */
export function useResource<T>(path: string | null): Resource<T> {
  const [round, setRound] = useState(0);
  const [loaded, setLoaded] = useState<Loaded<T>>({ key: null, data: undefined, error: null });
  const waiting = useRef<(() => void)[]>([]);
  const key = path === null ? null : `${round}:${path}`;

  useEffect(() => {
    if (path === null || key === null) return;
    let live = true;
    api<T>(path)
      .then((data) => {
        if (live) setLoaded({ key, data, error: null });
      })
      .catch((failure: ApiFailure) => {
        if (live) setLoaded((current) => ({ key, data: current.data, error: failure }));
      })
      .finally(() => {
        if (!live) return;
        const resolvers = waiting.current;
        waiting.current = [];
        resolvers.forEach((resolve) => resolve());
      });
    return () => {
      live = false;
    };
  }, [path, key]);

  const reload = useCallback(
    () =>
      path === null
        ? Promise.resolve()
        : new Promise<void>((resolve) => {
            waiting.current.push(resolve);
            setRound((n) => n + 1);
          }),
    [path],
  );

  const setData = useCallback((update: T | ((current: T | undefined) => T)) => {
    setLoaded((current) => ({
      ...current,
      data: typeof update === "function" ? (update as (c: T | undefined) => T)(current.data) : update,
    }));
  }, []);

  return {
    data: loaded.data,
    error: loaded.error,
    loading: path !== null && loaded.key !== key,
    reload,
    setData,
  };
}

/**
 * Run a write. `pending` drives the "Saving" label; `error` stays next to the work.
 * `run` resolves to the result, or `undefined` when it failed (the error is in state).
 */
export function useMutation<A extends unknown[], R>(action: (...args: A) => Promise<R>) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const actionRef = useRef(action);
  useEffect(() => {
    actionRef.current = action;
  }, [action]);

  const run = useCallback(async (...args: A): Promise<R | undefined> => {
    setPending(true);
    setError(null);
    try {
      return await actionRef.current(...args);
    } catch (failure) {
      setError(errorMessage(failure));
      return undefined;
    } finally {
      setPending(false);
    }
  }, []);

  return { run, pending, error, clearError: () => setError(null) };
}
