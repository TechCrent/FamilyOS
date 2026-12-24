export type Preference = "system" | "light" | "dark" | "gray";

export const APPEARANCE_KEY_PREFIX = "fos.appearance.v1.";

const PREFERENCES: Preference[] = ["system", "light", "dark", "gray"];

export function appearanceKey(username: string): string {
  return `${APPEARANCE_KEY_PREFIX}${username}`;
}

export function isPublicPath(pathname: string): boolean {
  return (
    pathname === "/" ||
    pathname === "/login" ||
    pathname === "/reset" ||
    pathname === "/unlock" ||
    pathname === "/rsvp"
  );
}

export function parseStoredPreference(raw: string | null): Preference {
  if (!raw) return "system";
  try {
    const parsed = JSON.parse(raw) as { version?: unknown; preference?: unknown };
    if (
      parsed &&
      parsed.version === 1 &&
      typeof parsed.preference === "string" &&
      PREFERENCES.includes(parsed.preference as Preference)
    ) {
      return parsed.preference as Preference;
    }
  } catch {
    return "system";
  }
  return "system";
}

/** Resolved paint choice. `system` means leave data-theme unset so CSS follows the OS. */
export function decideTheme(input: {
  pathname: string;
  token: string | null;
  username: string | null;
  stored: string | null;
  storageError?: boolean;
}): Preference {
  if (input.storageError) return "system";
  if (isPublicPath(input.pathname)) return "system";
  if (!input.token || !input.username) return "system";
  return parseStoredPreference(input.stored);
}

export function readAccountPreference(): Preference {
  if (typeof window === "undefined") return "system";
  try {
    const token = window.localStorage.getItem("fos.sessionId");
    const username = window.localStorage.getItem("fos.username");
    const stored = username ? window.localStorage.getItem(appearanceKey(username)) : null;
    return decideTheme({
      pathname: window.location.pathname,
      token,
      username,
      stored,
    });
  } catch {
    return "system";
  }
}

export function writeAccountPreference(preference: Preference): void {
  const token = window.localStorage.getItem("fos.sessionId");
  const username = window.localStorage.getItem("fos.username");
  if (!token || !username) return;
  window.localStorage.setItem(
    appearanceKey(username),
    JSON.stringify({ version: 1, preference }),
  );
}

export function applyDocumentTheme(preference: Preference): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  if (preference === "system") {
    root.removeAttribute("data-theme");
    root.style.colorScheme = "";
    return;
  }
  root.dataset.theme = preference;
  root.style.colorScheme = preference === "dark" ? "dark" : "light";
}

/** Inline, network-free. Must stay behaviourally identical to decideTheme. */
export const BLOCKING_THEME_SCRIPT = `(function(){
  try {
    var path = location.pathname;
    var pub = path === "/" || path === "/login" || path === "/reset" || path === "/unlock" || path === "/rsvp";
    var root = document.documentElement;
    function system(){
      root.removeAttribute("data-theme");
      root.style.colorScheme = "";
    }
    if (pub) { system(); return; }
    var token = null, username = null, raw = null;
    try {
      token = localStorage.getItem("fos.sessionId");
      username = localStorage.getItem("fos.username");
      if (token && username) raw = localStorage.getItem("fos.appearance.v1." + username);
    } catch (err) {
      system();
      return;
    }
    if (!token || !username) { system(); return; }
    var preference = "system";
    if (raw) {
      try {
        var parsed = JSON.parse(raw);
        var value = parsed && parsed.preference;
        if (parsed && parsed.version === 1 && (value === "system" || value === "light" || value === "dark" || value === "gray")) {
          preference = value;
        }
      } catch (err) {
        preference = "system";
      }
    }
    if (preference === "system") { system(); return; }
    root.setAttribute("data-theme", preference);
    root.style.colorScheme = preference === "dark" ? "dark" : "light";
  } catch (err) {
    try {
      document.documentElement.removeAttribute("data-theme");
      document.documentElement.style.colorScheme = "";
    } catch (err2) {}
  }
})();`;
