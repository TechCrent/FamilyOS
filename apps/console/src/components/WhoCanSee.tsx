"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId } from "@/lib/session";

type Viewer = { username: string; name: string; reason: string; you: boolean };

/**
 * "Who can see this" on a sensitive record (Batch 12.3): the exact list, worked out by the server from the
 * same rules that decide access. Only owners and managers get an answer; for anyone else nothing shows.
 */
export function WhoCanSee({ type, id }: { type: "Document" | "FinancialEntity"; id: string | null | undefined }) {
  const [rows, setRows] = useState<Viewer[] | null>(null);
  useEffect(() => {
    if (!id) return;
    let live = true;
    apiFetch<Viewer[]>(`/authz/audience/${type}/${id}/`, { familyGroupId: getFamilyGroupId() })
      .then((r) => live && setRows(r))
      .catch(() => live && setRows(null));
    return () => { live = false; };
  }, [type, id]);
  if (!rows) return null;
  return (
    <details className="who-can-see">
      <summary>Who can see this · {rows.length === 1 ? "only you" : `${rows.length} people`}</summary>
      <p className="muted">Everyone below can see it. Nobody else can.</p>
      <ul>
        {rows.map((r) => (
          <li key={r.username}><span>{r.you ? `${r.name} (you)` : r.name}</span><span>{r.reason}</span></li>
        ))}
      </ul>
    </details>
  );
}
