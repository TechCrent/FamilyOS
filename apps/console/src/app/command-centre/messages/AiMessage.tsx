"use client";

import { useRouter } from "next/navigation";
import { Sparkles } from "lucide-react";
import { ActionCardView } from "@/components/assistant/ActionCardView";
import type { ActionCard } from "@/components/assistant/types";
import { formatTime } from "@/lib/format";
import type { Msg } from "./parts";

/** The person who asked gets the whole card; everyone else only its name and state. */
type Card = ActionCard | { id: string; label: string; status: string; status_label: string };
export type AiInfo = { asked_by: string | null; mine: boolean; cards: Card[] };

/** FamilyAI's reply in a conversation: its words, and any card it made (in full only for the person who asked). */
export function AiMessage({ m, askedByName, onChanged }: {
  m: Msg & { ai?: AiInfo }; askedByName: string; onChanged: () => void;
}) {
  const router = useRouter();
  return (
    <li className="ai-msg" id={`msg-${m.id}`}>
      <div className="ai-bubble">
        <div className="ai-head"><Sparkles size={15} aria-hidden="true" /><strong>FamilyAI</strong>
          {askedByName ? <span className="muted small">for {askedByName}</span> : null}
          <span className="muted small">{formatTime(new Date(m.created_at))}</span></div>
        <p>{m.body}</p>
      </div>
      {(m.ai?.cards || []).map((c) => (m.ai?.mine && "rows" in c
        ? <ActionCardView key={c.id} card={c} onChange={onChanged} onOpen={(href) => router.push(href)} />
        : <div key={c.id} className="ai-card"><strong>{c.label}</strong><span className="muted small">{c.status_label}</span></div>
      ))}
    </li>
  );
}
