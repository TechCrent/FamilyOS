"use client";

import { useEffect, useState } from "react";
import { formatRelative } from "@/lib/format";
import { assistantApi } from "./useAsk";

type Summary = { id: string; title: string; updated_at: string; outcome?: string };

/** Past chats in the mini assistant, newest first. One click carries on with it. */
export function ChatList({ openId, onOpen }: { openId: string | null; onOpen: (id: string) => void }) {
  const [chats, setChats] = useState<Summary[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    assistantApi<Summary[]>("conversations/").then((rows) => { if (live) setChats(rows); }).catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, []);

  if (failed) return <p className="notice notice-error" role="alert">Couldn&apos;t load your chats.</p>;
  if (chats === null) return <p className="muted" role="status">Loading</p>;
  if (!chats.length) return <p className="muted">No chats yet.</p>;
  return (
    <ul className="ai-pop-chats" aria-label="Chats">
      {chats.map((c) => (
        <li key={c.id}>
          <button type="button" aria-current={c.id === openId ? "true" : undefined} onClick={() => onOpen(c.id)}>
            <span>{c.title}</span>
            <span className="muted small">{c.outcome || formatRelative(c.updated_at)}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
