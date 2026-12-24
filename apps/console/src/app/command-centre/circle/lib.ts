import { API_BASE, apiFetch, authFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";

/** The console's Circle mode. */

export type MemberType = { id: string; name: string; description: string; retired: boolean; people?: number };
export type Share = { kind: string; id: string; record_id: string; name: string; access: string; purpose: string; until: string | null; shared_by: string | null; since: string };
export type CirclePerson = {
  account_id: string; username: string; person_id: string | null; name: string;
  types: MemberType[]; connected_through: { id: string; name: string }[];
  phone: string; email: string; needs_details: boolean; active: boolean; last_sign_in: string | null;
  notes?: string; shared?: Share[]; invited_by?: string | null; since?: string | null;
  has_photo?: boolean; changes?: ProfileChange[]; messages?: boolean;
};

/** A change to a Circle person's details, from what to what (logged for their own edits and the console's). */
export type ProfileChange = { field: string; label: string; from: string; to: string; by: string | null; by_self: boolean; at: string };

/** A Circle person's photo as a local object URL (the server only serves it to a signed-in console). */
export async function circlePhotoUrl(accountId: string): Promise<string | null> {
  const token = getToken();
  if (!token) return null;
  const headers: Record<string, string> = {};
  const family = getFamilyGroupId();
  if (family) headers["X-Family-Group-Id"] = family;
  const response = await authFetch(`${API_BASE}/circle/people/${accountId}/photo/`, { headers });
  if (!response.ok) return null;
  return URL.createObjectURL(await response.blob());
}

export function circle<T = unknown>(path: string, method = "GET", body?: unknown): Promise<T> {
  return apiFetch<T>(`/circle${path}`, { method, token: getToken(), familyGroupId: getFamilyGroupId(), body: body === undefined ? undefined : JSON.stringify(body) });
}

export function auth<T = unknown>(path: string): Promise<T> {
  return apiFetch<T>(`/auth${path}`, { token: getToken(), familyGroupId: getFamilyGroupId() });
}
