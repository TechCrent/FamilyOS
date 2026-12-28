import { signRequest } from "./deviceKey";
import { checkPaused, isPaused, isPausedResponse, setPaused } from "./paused";

/**
 * FamilyAI's calls to the server. The server address comes from the family app on this phone (its link service
 * says where it is signed in), so FamilyAI always talks to the same server as the family app. The value here is
 * only a placeholder until the family app has answered.
 */
let apiBase = "http://localhost:8000/api/v1";

export function setApiBase(base: string) {
  if (base) apiBase = base.replace(/\/+$/, "");
}

export function getApiBase() {
  return apiBase;
}

export type ApiFailure = Error & { code?: string; status?: number; details?: unknown };

/** "check": the family app hasn't been seen on the phone lately; ask it again (ADR 0005). */
type SessionProblem = "locked" | "ended" | "check" | "two_step";
let onSessionProblem: ((problem: SessionProblem) => void) | null = null;

export function setSessionProblemHandler(handler: ((problem: SessionProblem) => void) | null) {
  onSessionProblem = handler;
}

function failure(message: string, code?: string, status?: number, details?: unknown): ApiFailure {
  const error = new Error(message) as ApiFailure;
  error.code = code;
  error.status = status;
  error.details = details;
  return error;
}

/** The server is switched off for now (emergency shutdown): the Paused screen takes over; nobody is signed out. */
function pausedFailure(): ApiFailure {
  setPaused(true);
  return failure("This is switched off for now.", "service_paused", 503);
}

/** A file saved from the server (downloads can't go through apiFetch): call with the answer's status. */
export async function checkDownload(status: number): Promise<void> {
  if (status !== 503) return;
  // Only the server's own "paused" answer counts; any other 503 is an ordinary failure.
  if (await checkPaused(apiBase)) throw pausedFailure();
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit & { token?: string | null; familyGroupId?: string | null } = {},
): Promise<T> {
  const { token, familyGroupId, ...init } = options;
  // While paused nothing asks the server: the Paused screen checks on its own, every 30 seconds.
  if (isPaused()) throw failure("This is switched off for now.", "service_paused", 503);
  const headers: Record<string, string> = { "Content-Type": "application/json", ...(init.headers as Record<string, string>) };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (familyGroupId) headers["X-Family-Group-Id"] = familyGroupId;
  if (token) {
    const proof = await signRequest(init.method || "GET", `${apiBase}${path}`).catch(() => null);
    if (proof) headers["X-Session-Proof"] = proof;
  }
  let response: Response;
  try {
    response = await fetch(`${apiBase}${path}`, { ...init, headers });
  } catch {
    throw failure("Could not reach the server. Check your connection and try again.", "network_error");
  }
  if (response.status === 204) return undefined as T;
  let data: { error?: { code?: string; message?: string; details?: unknown } } | undefined;
  try {
    data = await response.json();
  } catch {
    if (!response.ok) throw failure("The server could not complete this. Try again shortly.", "server_error", response.status);
    return undefined as T;
  }
  if (!response.ok) {
    const code = data?.error?.code;
    if (isPausedResponse(response.status, code)) throw pausedFailure();
    if (token && code === "session_idle_locked") onSessionProblem?.("locked");
    if (token && (code === "authentication_failed" || code === "not_authenticated")) onSessionProblem?.("ended");
    if (token && code === CHECK_NEEDED) onSessionProblem?.("check");
    if (token && code === "two_step_required") onSessionProblem?.("two_step");
    throw failure(data?.error?.message || "Request failed", code, response.status, data?.error?.details);
  }
  return data as T;
}

/** A picture from the server as a data address (stage 10): it needs the same sign-in as any other call. */
export async function apiPicture(path: string, options: { token?: string | null; familyGroupId?: string | null }): Promise<string> {
  const headers: Record<string, string> = {};
  if (options.token) headers.Authorization = `Bearer ${options.token}`;
  if (options.familyGroupId) headers["X-Family-Group-Id"] = options.familyGroupId;
  if (options.token) {
    const proof = await signRequest("GET", `${apiBase}${path}`).catch(() => null);
    if (proof) headers["X-Session-Proof"] = proof;
  }
  if (isPaused()) throw failure("This is switched off for now.", "service_paused", 503);
  const response = await fetch(`${apiBase}${path}`, { headers });
  if (response.status === 503) {
    const body = await response.clone().json().catch(() => undefined);
    if (isPausedResponse(503, body?.error?.code)) throw pausedFailure();
  }
  const kind = response.headers.get("content-type") || "";
  if (!response.ok || !kind.startsWith("image/")) throw failure("That picture can't be shown.", "picture", response.status);
  const blob = await response.blob();
  return await new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(failure("That picture can't be shown.", "picture"));
    reader.readAsDataURL(blob);
  });
}

/** The server wants the family app checked again first: about the link, not about what this person may see. */
export const CHECK_NEEDED = "familyai_check_needed";

/** This phone's sign-in ended or wasn't accepted. The server answers these with 403 as well, but they say nothing about
 * what the person may see, and the request was turned away before anything was done. */
export function isSignInProblem(error: unknown) {
  const code = (error as ApiFailure | null)?.code;
  return code === "authentication_failed" || code === "not_authenticated" || code === CHECK_NEEDED;
}

export function isForbidden(error: unknown) {
  const e = error as ApiFailure | null;
  return Boolean(e && !isSignInProblem(e) && (e.status === 403 || e.code === "permission_denied" || e.code === "forbidden"));
}

export const NO_ACCESS = "You don't have access to this.";

export function loadError(error: unknown, fallback?: string) {
  if (isSignInProblem(error)) return "FamilyAI couldn't connect. Try again.";
  return isForbidden(error) ? NO_ACCESS : errorText(error, fallback);
}

export function errorText(error: unknown, fallback = "Something went wrong. Try again.") {
  return error instanceof Error && error.message ? error.message : fallback;
}

/** A signed-in download made outside apiFetch (the app's own update): where to ask, and what to send with it. */
export async function downloadRequest(path: string, token?: string | null, familyGroupId?: string | null): Promise<{ url: string; headers: Record<string, string> }> {
  const url = `${apiBase}${path}`;
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (familyGroupId) headers["X-Family-Group-Id"] = familyGroupId;
  const proof = token ? await signRequest("GET", url).catch(() => null) : null;
  if (proof) headers["X-Session-Proof"] = proof;
  return { url, headers };
}
