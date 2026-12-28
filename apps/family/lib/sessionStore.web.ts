/** Nothing about the session is kept in the browser: the server is asked who is signed in (ADR 0007). */
import { API_BASE } from "./api";
import { signRequest } from "./deviceKey";
import type { Session } from "./sessionData";
import { sessionHeaders } from "./transport";

/** Stands where a phone has its token. It isn't a secret and is never sent. */
const COOKIE_SESSION = "cookie";

export async function readSession(): Promise<Session | null> {
  const url = `${API_BASE}/auth/session/`;
  const proof = await signRequest("GET", url).catch(() => null);
  if (!proof) return null;
  try {
    const response = await fetch(url, { headers: { ...sessionHeaders(COOKIE_SESSION, "GET"), "X-Session-Proof": proof } });
    if (!response.ok) return null;
    const info = (await response.json()) as { username?: string; family_group_id?: string | null };
    return info.username ? { token: COOKIE_SESSION, username: info.username, familyGroupId: info.family_group_id || null } : null;
  } catch {
    return null;
  }
}

export async function writeSession(_session: Session): Promise<void> {}

export async function clearSession(): Promise<void> {}
