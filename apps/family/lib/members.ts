import { useMemo } from "react";
import { useApi } from "./useApi";
import { useSession } from "./session";

type Member = { username?: string | null; display_name: string; person_id?: string; is_deceased?: boolean; has_photo?: boolean };

/** Names for usernames, from the family directory this person may see. Falls back to the username. */
export function useMemberNames() {
  const { session } = useSession();
  const members = useApi<Member[]>("/families/members/?with_generation=false");
  const nameOf = useMemo(() => {
    const names = new Map((members.data || []).filter((m) => m.username).map((m) => [m.username as string, m.display_name]));
    return (username?: string | null) => (username ? names.get(username) || username : "");
  }, [members.data]);
  return { nameOf, me: session?.username || null, loaded: Boolean(members.data), members };
}
