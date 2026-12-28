/** How a request shows who is signed in. On a phone: the session's token. In a browser: transport.web.ts. */
export function sessionHeaders(token: string | null | undefined, _method: string): Record<string, string> {
  return token ? { Authorization: `Bearer ${token}` } : {};
}
