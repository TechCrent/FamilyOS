import { isQuiet } from "./touchActivity";
import { signRequest } from "./deviceKey";
import { checkPaused, isPausedResponse, setPaused } from "./paused";
import { phoneId } from "./phoneId";
import { phoneModel } from "./phoneModel";

const API_BASE =
  process.env.EXPO_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

export type ApiFailure = Error & { code?: string; status?: number; details?: unknown };

/** "two_step": the deadline to turn on two-step sign-in passed; only setting it up works. */
type SessionProblem = "locked" | "ended" | "two_step";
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

export async function apiFetch<T>(
  path: string,
  options: RequestInit & {
    token?: string | null;
    familyGroupId?: string | null;
  } = {},
): Promise<T> {
  const { token, familyGroupId, ...init } = options;
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init.headers as Record<string, string>),
  };
  if (token) headers.Authorization = `Bearer ${token}`;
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
    throw failure(data?.error?.message || "Request failed", code, response.status, data?.error?.details);
  }
  return data as T;
}

/** A refusal: the section or action is simply not this person's to see. */
export function isForbidden(error: unknown) {
  const e = error as ApiFailure | null;
  return Boolean(e && (e.status === 403 || e.code === "permission_denied" || e.code === "forbidden"));
}

export function errorText(error: unknown, fallback = "Something went wrong. Try again.") {
  return error instanceof Error && error.message ? error.message : fallback;
}

export { API_BASE };

/** Headers for raw requests (uploads and downloads) that can't go through apiFetch's JSON body. */
export function authHeaders(token?: string | null, familyGroupId?: string | null): Record<string, string> {
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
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
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (familyGroupId) headers["X-Family-Group-Id"] = familyGroupId;
  const proof = token ? await signRequest("GET", url).catch(() => null) : null;
  if (proof) headers["X-Session-Proof"] = proof;
  return { url, headers };
}
