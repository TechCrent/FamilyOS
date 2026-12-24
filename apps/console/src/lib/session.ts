/**
 * The console's session. The session itself
 * is a cookie the page can't read; the page keeps only its id (to sign requests), the family and the
 * username, none of them secret.
 */
import { forgetSessionKey } from "./deviceKey";

const SESSION_KEY = "fos.sessionId";
const FAMILY_KEY = "fos.familyGroupId";
const USER_KEY = "fos.username";

export function getSessionId(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(SESSION_KEY);
}

/** Whether this browser is signed in. Not a credential: the session is in an HttpOnly cookie. */
export function getToken(): string | null {
  return getSessionId();
}

export function getFamilyGroupId(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(FAMILY_KEY);
}

export function getUsername(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(USER_KEY);
}

export function setSession(input: { sessionId: string; familyGroupId?: string | null; username?: string }) {
  window.localStorage.setItem(SESSION_KEY, input.sessionId);
  window.localStorage.removeItem("fos.token"); // from before the cookie
  if (input.familyGroupId) window.localStorage.setItem(FAMILY_KEY, input.familyGroupId);
  if (input.username) window.localStorage.setItem(USER_KEY, input.username);
}

/** The username as the server has it now; it may have been changed on another device. */
/** Fired when the signed-in username changes, so the page's own copy of it can follow. */
export const USERNAME_CHANGED = "fos:username";

export function rememberUsername(username: string) {
  if (window.localStorage.getItem(USER_KEY) === username) return;
  window.localStorage.setItem(USER_KEY, username);
  window.dispatchEvent(new Event(USERNAME_CHANGED));
}

export function setFamilyGroupId(familyGroupId: string | null) {
  if (familyGroupId) window.localStorage.setItem(FAMILY_KEY, familyGroupId);
}

export function clearSession() {
  for (const key of [SESSION_KEY, FAMILY_KEY, USER_KEY, "fos.token"]) window.localStorage.removeItem(key);
  void forgetSessionKey();
}
