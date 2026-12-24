import { useSession } from "./session";

/** Where this app's update page is, and how it reaches the server (see updates.ts). */
export const UPDATE_LINK = "familyos-outsider://update?check=1";
export const UPDATE_PAGE = "/update?check=1&go=1";

export function useUpdateAccess() {
  const { call, session } = useSession();
  return { call, access: () => ({ token: session?.token, familyGroupId: session?.familyGroupId }) };
}
