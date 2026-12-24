/**
 * The page the console was on when it locked or the session ran out, so signing back in returns there. Kept in this browser only, for the same person only, and forgotten once used or on Sign out.
 */
import { getUsername } from "./session";

const KEY = "fos.returnTo";
const HOME = "/command-centre";

/** Call before leaving for /unlock or /login, and before the session is cleared. */
export function rememberPage() {
  const { pathname, search } = window.location;
  const user = getUsername();
  if (!user || !pathname.startsWith(HOME)) return; // already on the lock page: keep what was saved
  try {
    window.localStorage.setItem(KEY, JSON.stringify({ user, path: pathname + search }));
  } catch {
    // Storage unavailable: signing back in opens Home.
  }
}

export function forgetPage() {
  try {
    window.localStorage.removeItem(KEY);
  } catch {
    // Nothing was kept.
  }
}

/** Where to go after signing in. Only ever a page of this console, and only for the person who was on it. */
export function pageToReturnTo(): string {
  let path = HOME;
  try {
    const saved = JSON.parse(window.localStorage.getItem(KEY) || "null") as { user?: string; path?: string } | null;
    if (saved?.user === getUsername() && typeof saved?.path === "string" && /^\/command-centre(?:[/?]|$)/.test(saved.path)) path = saved.path;
  } catch {
    // Unreadable: Home.
  }
  forgetPage();
  return path;
}
