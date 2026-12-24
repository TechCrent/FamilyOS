"use client";

import { useEffect, useState } from "react";
import { API_BASE, authFetch } from "@/lib/api";
import { getFamilyGroupId } from "@/lib/session";

/** A family member's profile photo (develop-readiness R3), or nothing while it loads or if there isn't one. */
export function PersonPhoto({ personId, size = 32 }: { personId: string; size?: number }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    let made: string | null = null;
    setUrl(null); // never show the previous person's photo while this one loads
    authFetch(`${API_BASE}/families/people/${personId}/photo/`, { headers: { "X-Family-Group-Id": getFamilyGroupId() ?? "" }, cache: "no-cache" })
      .then(async (r) => {
        if (!r.ok || !live) return;
        made = URL.createObjectURL(await r.blob());
        if (live) setUrl(made);
      })
      .catch(() => undefined);
    return () => {
      live = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [personId]);
  if (!url) return null;
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={url} alt="" aria-hidden="true" width={size} height={size}
      style={{ width: size, height: size, borderRadius: "50%", objectFit: "cover", verticalAlign: "middle", marginRight: 8, border: "1px solid var(--line)" }} />
  );
}
