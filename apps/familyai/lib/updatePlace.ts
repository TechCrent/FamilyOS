import { useSession } from "./session";

/** Where this app's update page is, and how it reaches the server (see updates.ts). */
export const UPDATE_LINK = "familyai://settings/update?check=1";
export const UPDATE_PAGE = "/settings/update?check=1&go=1";

export function useUpdateAccess() {
  const { call, access } = useSession();
  return { call, access };
}
