/** What the family app keeps about a signed-in session. Pure, so it can be tested without a phone. */

export type Session = {
  token: string;
  familyGroupId: string | null;
  username: string;
};

/** Read a stored session; anything malformed or from another version counts as signed out. */
export function parseStoredSession(raw: string | null | undefined): Session | null {
  if (!raw) return null;
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!parsed || typeof parsed !== "object") return null;
  const value = parsed as Record<string, unknown>;
  if (value.version !== 1) return null;
  if (typeof value.token !== "string" || !value.token) return null;
  if (typeof value.username !== "string" || !value.username) return null;
  const familyGroupId = typeof value.familyGroupId === "string" && value.familyGroupId ? value.familyGroupId : null;
  return { token: value.token, username: value.username, familyGroupId };
}
