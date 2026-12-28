import { applyDocumentTheme } from "@/design/appearance";
import { signRequest } from "./deviceKey";
import { clearSession, getFamilyGroupId, getSessionId } from "./session";
import { rememberPage } from "./returnTo";
import { askStepUp } from "./stepUp";
import { isPausedAnswer, setPaused } from "./paused";
import { OFFLINE_TEXT, plainError } from "./plainError";

// The console reaches the server through its own address (next.config.ts rewrites /api/v1), so the
// session cookie is first-party and never visible to page scripts (§3a).
const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

const SAFE = new Set(["GET", "HEAD", "OPTIONS"]);

function cookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const hit = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`));
  return hit ? decodeURIComponent(hit.slice(name.length + 1)) : null;
}

/**
 * Every call to the server goes through here: the cookie goes along by itself; this adds the family,
 * the CSRF header for changes, and the device signature (§3b). Any Authorization header is dropped,
 * since the console no longer holds a token.
 */
export async function authFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers || {});
  headers.delete("Authorization");
  const method = (init.method || "GET").toUpperCase();
  if (!headers.get("X-Family-Group-Id")) {
    headers.delete("X-Family-Group-Id");
    const family = getFamilyGroupId();
    if (family) headers.set("X-Family-Group-Id", family);
  }
  if (!SAFE.has(method)) {
    const csrf = cookie("fos_csrf");
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }
  const session = getSessionId();
  if (session && typeof window !== "undefined") {
    const path = decodeURIComponent(new URL(url, window.location.origin).pathname);
    const proof = await signRequest(method, path, session).catch(() => null);
    if (proof) headers.set("X-Session-Proof", proof);
  }
  let response: Response;
  try {
    response = await fetch(url, { ...init, headers, credentials: "same-origin" });
  } catch (failure) {
    // A stopped call stays an AbortError; a dropped connection becomes a plain sentence.
    if ((failure as { name?: string } | null)?.name === "AbortError") throw failure;
    const offline = new Error(OFFLINE_TEXT) as Error & { code?: string };
    offline.code = "network_error";
    throw offline;
  }
  // The server is switched off for now: every call lands here, so one check covers the whole console.
  if (response.status === 503) {
    response.clone().json().then((body: unknown) => {
      if (isPausedAnswer(503, body)) setPaused(true);
    }).catch(() => undefined);
  }
  return response;
}

/** Shown in place of anything this person may not open; the same words whether it exists or not (Batch 12.2). */
export const NO_ACCESS = "You don't have access to this.";

export type ApiError = {
  error: { code: string; message: string; details?: unknown };
};

function baseHeaders(familyGroupId?: string | null) {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (familyGroupId) headers["X-Family-Group-Id"] = familyGroupId;
  return headers;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit & {
    token?: string | null;
    familyGroupId?: string | null;
  } = {},
): Promise<T> {
  // `token` is kept for older call sites; the session travels in the cookie.
  const { token: _token, familyGroupId, ...init } = options;
  void _token;
  let response: Response;
  try {
    response = await authFetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        ...baseHeaders(familyGroupId),
        ...(init.headers || {}),
      },
    });
  } catch (failure) {
    if ((failure as { name?: string } | null)?.name === "AbortError") throw failure;
    const offline = new Error(OFFLINE_TEXT) as Error & { code?: string };
    offline.code = "network_error";
    throw offline;
  }
  if (response.status === 204) {
    return undefined as T;
  }
  let data: unknown;
  try {
    data = await response.json();
  } catch {
    // A proxy or crash page instead of the API envelope.
    data = response.ok
      ? undefined
      : { error: { code: "server_error", message: "The server could not complete this. Try again shortly." } };
  }
  if (!response.ok) {
    const err = data as ApiError;
    // A risky console action needs the password and code again: ask once, then retry the action once.
    if (err.error?.code === "step_up_required" && !path.startsWith("/auth/step-up")
        && !(init.headers as Record<string, string> | undefined)?.["X-Step-Up-Retry"]) {
      if (await askStepUp(err.error.message)) {
        return apiFetch<T>(path, { ...options, headers: { ...(init.headers as Record<string, string> || {}), "X-Step-Up-Retry": "1" } });
      }
    }
    if (
      typeof window !== "undefined" &&
      err.error?.code === "session_idle_locked" &&
      !window.location.pathname.startsWith("/unlock")
    ) {
      rememberPage();
      window.location.href = "/unlock";
    }
    // The session was ended elsewhere (password reset, signed out everywhere,
    // device revoked): forget it and go back to sign-in.
    const ended = err.error?.code === "authentication_failed" || err.error?.code === "not_authenticated";
    const here = typeof window !== "undefined" ? window.location.pathname : "";
    if (ended && getSessionId() && here.startsWith("/command-centre")) {
      rememberPage();
      clearSession();
      applyDocumentTheme("system");
      window.location.href = "/login?ended=1";
    }
    // Opening something you may not see always reads the same, so it never hints that it exists.
    // Only a plain refusal: two-step, device approval and similar keep their own guidance.
    const refused = response.status === 403 && (init.method || "GET").toUpperCase() === "GET"
      && err.error?.code === "permission_denied";
    const error = new Error(refused ? NO_ACCESS : plainError(new Error(err.error?.message || ""), "Request failed")) as Error & { code?: string; status?: number; details?: unknown };
    error.code = refused ? "no_access" : err.error?.code;
    error.status = response.status;
    error.details = err.error?.details;
    throw error;
  }
  return data as T;
}

export { API_BASE };
