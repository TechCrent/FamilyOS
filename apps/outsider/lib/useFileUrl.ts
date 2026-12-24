import { useEffect, useState } from "react";
import { fileUrl } from "./api";
import { useSession } from "./session";

/** A short-lived link to a file on the server, for things that load by URL (§3b). Null until ready. */
export function useFileUrl(path: string | null): string | null {
  const { session } = useSession();
  const token = session?.token;
  const family = session?.familyGroupId;
  const [made, setMade] = useState<{ path: string; url: string } | null>(null);
  useEffect(() => {
    let live = true;
    if (!path || !token) return;
    fileUrl(path, token, family).then((url) => { if (live) setMade({ path, url }); }).catch(() => undefined);
    return () => {
      live = false;
    };
  }, [path, token, family]);
  return made && made.path === path ? made.url : null;
}
