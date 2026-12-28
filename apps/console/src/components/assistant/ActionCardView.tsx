"use client";

import { useEffect, useId, useState, type FormEvent } from "react";
import { Check, CircleAlert, Clock, Send, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { TextField } from "@/components/ui/TextField";
import { keepDraft } from "@/lib/draft";
import { pageFor } from "@/lib/navigation";
import { recordsChanged } from "@/lib/recordsChanged";
import { EditCard } from "./EditCard";
import type { ActionCard } from "./types";
import { assistantApi, said } from "./useAsk";

const PAGES: Record<string, string> = {
  Task: "/command-centre/tasks", ApprovalRequest: "/command-centre/approvals", AssistantReminder: "/command-centre/ask?view=briefing",
  Conversation: "/command-centre/messages",
};

/** Where to see what a card made. */
function placeOf({ result }: ActionCard): string | null {
  if (result.area) return pageFor({ kind: "area", id: result.area });
  if (!result.type || !result.id) return null;
  if (result.type === "Conversation") return `${PAGES.Conversation}?id=${encodeURIComponent(result.id)}`;
  return pageFor({ type: result.type, id: result.id }) || PAGES[result.type] || null;
}

const ICON = { done: Check, sent_for_approval: Send, failed: CircleAlert, cancelled: X, expired: Clock, waiting: Clock };

/**
 * What FamilyAI is ready to do. In the console it is always confirmed by hand: Confirm is never
 * pressed for anyone, and money or sharing asks for the password as well.
 */
export function ActionCardView({ card, onChange, onOpen }: {
  card: ActionCard; onChange: (next: ActionCard) => void; onOpen: (href: string) => void;
}) {
  const [busy, setBusy] = useState<"confirm" | "cancel" | null>(null);
  const [late, setLate] = useState(false);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const field = useId();
  const waiting = card.status === "waiting" && !late;

  useEffect(() => {
    if (card.status !== "waiting") return;
    const t = window.setTimeout(() => setLate(true), Math.min(Math.max(0, new Date(card.expires_at).getTime() - Date.now()), 2 ** 31 - 1));
    return () => window.clearTimeout(t);
  }, [card.status, card.expires_at]);

  async function act(what: "confirm" | "cancel") {
    if (busy) return;
    setBusy(what);
    setError(null);
    try {
      const next = await assistantApi<ActionCard>(`actions/${card.id}/${what}/`, {
        method: "POST",
        body: JSON.stringify(what === "cancel" ? {} : { fingerprint: card.fingerprint, ...(card.sensitive ? { password, code: code.replace(/\s+/g, "") } : {}) }),
      });
      onChange(next);
      const o = next.result.open;
      if (what === "confirm" && next.status === "done" && o) {
        keepDraft(o.id, o.draft);
        onOpen(`${PAGES.Conversation}?id=${encodeURIComponent(o.id)}`);
      } else if (what === "confirm" && (next.status === "done" || next.status === "sent_for_approval")) recordsChanged();
    } catch (err) {
      setError(said(err, "That didn't work. Try again."));
    } finally {
      setPassword("");
      setCode("");
      setBusy(null);
    }
  }

  const state = waiting ? "waiting" : card.status === "waiting" ? "expired" : card.status;
  const Icon = ICON[state];
  const href = state === "done" || state === "sent_for_approval" ? placeOf(card) : null;
  if (waiting && editing) return <EditCard card={card} onChange={onChange} onClose={() => setEditing(false)} />;
  return (
    <form className={`ai-card ${state}`} aria-label={card.title} onSubmit={(e: FormEvent) => { e.preventDefault(); void act("confirm"); }}>
      <p className="ai-card-title">{card.title}</p>
      <dl>
        {card.rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
      {waiting ? (
        <>
          {card.sensitive ? (
            <div className="ai-card-proof">
              <TextField id={`${field}-p`} label="Your password" type="password" reveal autoComplete="current-password" value={password}
                onChange={(e) => setPassword(e.target.value)} />
              <TextField id={`${field}-c`} label="Authenticator code" inputMode="numeric" autoComplete="one-time-code" maxLength={8} value={code}
                onChange={(e) => setCode(e.target.value)} />
            </div>
          ) : null}
          {error ? <p className="ui-error" role="alert">{error}</p> : null}
          <div className="ai-card-do">
            {card.missing?.length ? <Button type="button" onClick={() => setEditing(true)}>Fill in the rest</Button> : (
              <Button type="submit" disabled={busy !== null || (card.sensitive && !password)}>{busy === "confirm" ? "Doing it" : "Confirm"}</Button>
            )}
            <Button type="button" variant="secondary" disabled={busy !== null} onClick={() => void act("cancel")}>Cancel</Button>
            {card.can_edit && !card.missing?.length ? <button type="button" className="ui-btn quiet" disabled={busy !== null} onClick={() => setEditing(true)}>Edit</button> : null}
          </div>
        </>
      ) : (
        <div className="ai-card-end" role="status">
          <span className="ai-card-mark"><Icon size={15} aria-hidden="true" /></span>
          <span>{state === "expired" ? "Expired. Ask again." : card.status_label}</span>
          {href ? <button type="button" className="ui-btn quiet small" onClick={() => onOpen(href)}>{card.result.next || "Open"}</button> : null}
          {state === "failed" && card.result.reason ? <p>{card.result.reason}</p> : null}
        </div>
      )}
    </form>
  );
}
