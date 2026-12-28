import { plainError } from "./plainError";
import { ON_WEB } from "./onWeb";
import { isQuiet } from "./touchActivity";
import { phoneId } from "./phoneId";
import { phoneModel } from "./phoneModel";
import { signRequest } from "./deviceKey";
import { answerPasskey } from "./passkeyAsk";
import { sessionHeaders } from "./transport";
import { checkPaused, isPausedResponse, setPaused } from "./paused";

// In a browser the API is on the same address as the page, so the session cookie never leaves it (ADR 0007).
const API_BASE = ON_WEB ? "/api/v1" :
  process.env.EXPO_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

export type ApiFailure = Error & { code?: string; status?: number; details?: unknown };

/** "two_step": the deadline to turn on two-step sign-in passed; only setting it up works.
 *  "time_up": today's time on the web is used up (web version only). */
type SessionProblem = "locked" | "ended" | "two_step" | "time_up";
let onSessionProblem: ((problem: SessionProblem) => void) | null = null;

/** The session provider listens here, so any screen's call can lock or end the session. */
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
  if (await checkPaused(API_BASE)) throw pausedFailure();
}

type Options = RequestInit & { token?: string | null; familyGroupId?: string | null };

export async function apiFetch<T>(path: string, options: Options = {}): Promise<T> {
  try {
    return await fetchOnce<T>(path, options);
  } catch (error) {
    // On the web some actions need the passkey again: ask, then send the same request with the answer.
    const { token, familyGroupId } = options;
    const more = token ? await answerPasskey(error, (p: string, init: RequestInit) => fetchOnce(p, { ...init, token, familyGroupId })) : null;
    if (!more) throw error;
    return fetchOnce<T>(path, { ...options, headers: { ...(options.headers as Record<string, string>), ...more } });
  }
}

async function fetchOnce<T>(path: string, options: Options): Promise<T> {
  const { token, familyGroupId, ...init } = options;
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init.headers as Record<string, string>),
    ...sessionHeaders(token, init.method || "GET"),
  };
  if (familyGroupId) headers["X-Family-Group-Id"] = familyGroupId;
  const model = phoneModel();
  if (model) headers["X-Device-Model"] = model;
  if (path.startsWith("/auth/")) {
    const phone = phoneId();
    if (phone) headers["X-Phone-Id"] = phone;
  }
  if (token && isQuiet()) headers["X-Quiet-Refresh"] = "1"; // not someone using the app: the idle lock still counts
  // Every request with the session is signed by this phone's key (§3b).
  if (token) {
    const proof = await signRequest(init.method || "GET", `${API_BASE}${path}`).catch(() => null);
    if (proof) headers["X-Session-Proof"] = proof;
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { ...init, headers });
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
    if (token && code === "two_step_required") onSessionProblem?.("two_step");
    if (token && code === "web_time_up") onSessionProblem?.("time_up");
    throw failure(data?.error?.message || "Request failed", code, response.status, data?.error?.details);
  }
  return data as T;
}

/** A refusal: the section or action is simply not this person's to see. */
/** A picture from the server as a data address (stage 10): it needs the same sign-in as any other call. */
export async function apiPicture(path: string, options: { token?: string | null; familyGroupId?: string | null }): Promise<string> {
  const headers = sessionHeaders(options.token, "GET");
  if (options.familyGroupId) headers["X-Family-Group-Id"] = options.familyGroupId;
  if (options.token && isQuiet()) headers["X-Quiet-Refresh"] = "1";
  if (options.token) {
    const proof = await signRequest("GET", `${API_BASE}${path}`).catch(() => null);
    if (proof) headers["X-Session-Proof"] = proof;
  }
  const response = await fetch(`${API_BASE}${path}`, { headers });
  if (response.status === 503) {
    const body = await response.json().catch(() => undefined);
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

export function isForbidden(error: unknown) {
  const e = error as ApiFailure | null;
  return Boolean(e && (e.status === 403 || e.code === "permission_denied" || e.code === "forbidden"));
}

/** Shown in place of anything a person may not open. The same words whether it exists or not (Batch 12.2). */
export const NO_ACCESS = "You don't have access to this.";

/** A screen's load failed: a refusal becomes NO_ACCESS, anything else its own message. */
export function loadError(error: unknown, fallback?: string) {
  return isForbidden(error) ? NO_ACCESS : errorText(error, fallback);
}

export function errorText(error: unknown, fallback = "Something went wrong. Try again.") {
  return plainError(error, fallback);
}

export { API_BASE };

/** Headers for raw requests (uploads and downloads) that can't go through apiFetch's JSON body. */
export function authHeaders(token?: string | null, familyGroupId?: string | null): Record<string, string> {
  const headers = sessionHeaders(token, "POST");
  if (familyGroupId) headers["X-Family-Group-Id"] = familyGroupId;
  return headers;
}

/** A multipart upload. The phone sets the boundary, so no Content-Type here. Errors arrive as ApiFailure. */
export async function apiUpload<T>(path: string, form: FormData, token?: string | null, familyGroupId?: string | null): Promise<T> {
  let response: Response;
  try {
    const headers = authHeaders(token, familyGroupId);
    const proof = token ? await signRequest("POST", `${API_BASE}${path}`).catch(() => null) : null;
    if (proof) headers["X-Session-Proof"] = proof;
    response = await fetch(`${API_BASE}${path}`, { method: "POST", headers, body: form });
  } catch {
    throw failure("Could not reach the server. Check your connection and try again.", "network_error");
  }
  const data = await response.json().catch(() => undefined);
  if (!response.ok) {
    const code = data?.error?.code;
    if (isPausedResponse(response.status, code)) throw pausedFailure();
    if (token && code === "session_idle_locked") onSessionProblem?.("locked");
    throw failure(data?.error?.message || "Upload failed", code, response.status, data?.error?.details);
  }
  return data as T;
}

/**
 * A link to a file for things that load by URL (photos, voice notes, downloads), where each fetch can't
 * be signed: a ticket good for one path for 60 seconds (§3b).
 */
export async function fileUrl(path: string, token?: string | null, familyGroupId?: string | null): Promise<string> {
  const server = `${API_BASE.replace(/^https?:\/\/[^/]+/, "")}${path.split("?")[0]}`;
  const { ticket } = await apiFetch<{ ticket: string }>("/auth/file-ticket/", {
    method: "POST", token, familyGroupId, body: JSON.stringify({ path: server }),
  });
  return `${API_BASE}${path}${path.includes("?") ? "&" : "?"}ticket=${encodeURIComponent(ticket)}`;
}

/** A signed-in download made outside apiFetch (the app's own update): where to ask, and what to send with it. */
export async function downloadRequest(path: string, token?: string | null, familyGroupId?: string | null): Promise<{ url: string; headers: Record<string, string> }> {
  const url = `${API_BASE}${path}`;
  const headers = sessionHeaders(token, "GET");
  if (familyGroupId) headers["X-Family-Group-Id"] = familyGroupId;
  const proof = token ? await signRequest("GET", url).catch(() => null) : null;
  if (proof) headers["X-Session-Proof"] = proof;
  return { url, headers };
}
