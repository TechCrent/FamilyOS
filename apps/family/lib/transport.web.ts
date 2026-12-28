/** In a browser the session is a cookie the page can't read (ADR 0007). The page says which app it is, and sends the
 *  check token with every change. */
const CSRF = "__Host-fos_web_csrf=";

export function sessionHeaders(token: string | null | undefined, method: string): Record<string, string> {
  if (!token) return {};
  const headers: Record<string, string> = { "X-FOS-App": "family_web" };
  if (method.toUpperCase() !== "GET") {
    const csrf = document.cookie.split("; ").find((c) => c.startsWith(CSRF))?.slice(CSRF.length);
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }
  return headers;
}
