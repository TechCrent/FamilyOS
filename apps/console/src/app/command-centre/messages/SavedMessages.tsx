"use client";

import { useCallback, useEffect, useState } from "react";
import { X } from "lucide-react";
import { LoadState } from "@/components/ui/LoadState";
import { apiFetch } from "@/lib/api";
import { formatRelative } from "@/lib/format";
import { getFamilyGroupId, getToken } from "@/lib/session";
import type { Msg } from "./parts";

type Saved = Msg & { conversation_id: string; conversation: string };

const ctx = () => ({ token: getToken(), familyGroupId: getFamilyGroupId() });

/** The messages you saved, from every chat you're in. Choosing one opens its chat at that message. */
export function SavedMessages({ refresh, onOpen, onChanged, onError }: {
  /** Changes when a message may have been saved or removed in the open chat. */
  refresh: unknown; onOpen: (conversation: string, message: string) => void; onChanged: (conversation: string) => void; onError: (e: string) => void;
}) {
  const [rows, setRows] = useState<Saved[] | null>(null);
  const load = useCallback(() => apiFetch<Saved[]>("/messages/bookmarks/", ctx()).then(setRows)
    .catch((err: Error) => { setRows((cur) => cur ?? []); onError(err.message); }), [onError]);
  useEffect(() => void load(), [load, refresh]);

  const remove = (m: Saved) => apiFetch(`/messages/conversations/${m.conversation_id}/messages/${m.id}/`, { method: "POST", ...ctx(), body: JSON.stringify({ action: "bookmark" }) })
    .then(() => { onChanged(m.conversation_id); return load(); }).catch((err: Error) => onError(err.message));

  if (!rows) return <LoadState label="Loading saved messages" />;
  return (
    <ul aria-label="Saved messages">
      {rows.map((m) => (
        <li key={m.id} className="chat-saved">
          <button type="button" className="chat-row" onClick={() => onOpen(m.conversation_id, m.id)}>
            <span className="chat-row-main">
              <span className="chat-row-top"><span className="chat-title">{m.conversation}</span><span className="chat-time">{formatRelative(m.created_at)}</span></span>
              <span className="chat-row-bottom"><span className="chat-snippet">{m.author ? `${m.author}: ` : ""}{m.body || "Photo or file"}</span></span>
            </span>
          </button>
          <button type="button" className="ui-icon-btn" aria-label="Remove from saved" title="Remove from saved" onClick={() => void remove(m)}><X size={14} aria-hidden="true" /></button>
        </li>
      ))}
      {!rows.length ? <li className="empty-line">Nothing saved yet.</li> : null}
    </ul>
  );
}
