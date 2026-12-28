"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { CalendarCheck, Check, Sparkles } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { ActionCardView } from "@/components/assistant/ActionCardView";
import { Button } from "@/components/ui/Button";
import { PersonPicker } from "@/components/ui/PersonPicker";
import { getFamilyGroupId, getToken } from "@/lib/session";
import type { ActionCard } from "@/components/assistant/types";
import { formatTime } from "@/lib/format";
import type { Msg } from "./parts";

/** The person who asked gets the whole card; everyone else only its name and state. */
type Card = ActionCard | { id: string; label: string; status: string; status_label: string };
type Draft = {
  id: string; status: "draft" | "added" | "dropped" | "expired"; mine: boolean; sensitive: boolean; title: string; summary: string;
  can_add: boolean; facts: { label: string; value: string; by: string; at: string; sure: boolean }[]; uncertain: string[];
  suggestions: { by: string; text: string }[]; privacy_options: { id: string; label: string }[];
  people?: { id: string; name: string }[];
};
export type AiInfo = { asked_by: string | null; mine: boolean; cards: Card[]; draft: Draft | null };

const ctx = () => ({ token: getToken() ?? undefined, familyGroupId: getFamilyGroupId() ?? undefined });

/** FamilyAI's reply in a conversation: its words, any card it made (state only) and any event draft. */
export function AiMessage({ m, convId, askedByName, onChanged, onError }: {
  m: Msg & { ai?: AiInfo }; convId: string; askedByName: string; onChanged: () => void; onError: (e: string) => void;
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
      {m.ai?.draft ? <DraftCard d={m.ai.draft} convId={convId} onChanged={onChanged} onError={onError} /> : null}
    </li>
  );
}

function DraftCard({ d, convId, onChanged, onError }: { d: Draft; convId: string; onChanged: () => void; onError: (e: string) => void }) {
  const [privacy, setPrivacy] = useState<string | null>(null);
  const [about, setAbout] = useState<string[]>((d.people || []).map((p) => p.id));
  const [suggesting, setSuggesting] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const open = d.status === "draft";

  async function run(action: string, body: object) {
    setBusy(true);
    try {
      await apiFetch(`/messages/conversations/${convId}/drafts/${d.id}/${action}/`, { method: "POST", ...ctx(), body: JSON.stringify(body) });
      setSuggesting(false);
      setText("");
      onChanged();
    } catch (err) {
      onError(err instanceof Error ? err.message : "That didn't work. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="ai-draft">
      <div className="ai-head"><CalendarCheck size={16} aria-hidden="true" /><span className="muted small">Event draft</span></div>
      <h4>{d.title}</h4>
      {d.summary ? <p>{d.summary}</p> : null}
      <dl>
        {d.facts.map((f, i) => (
          <div key={`${f.label}${i}`}><dt>{f.label}</dt><dd>{f.value}<span className="muted small">{f.sure ? `From ${f.by}, ${formatTime(new Date(f.at))}` : "Not sure"}</span></dd></div>
        ))}
      </dl>
      {d.uncertain.map((u) => <p key={u} className="muted small"><em>{u}</em></p>)}
      {d.suggestions.map((s, i) => <p key={i} className="ai-suggestion"><span className="muted small">{s.by} suggests</span>{s.text}</p>)}
      {d.status === "added" ? <p className="ai-done"><Check size={16} aria-hidden="true" /> Added to the family timeline</p> : null}
      {d.status === "expired" ? <p className="muted small">This draft has expired.</p> : null}
      {d.status === "dropped" ? <p className="muted small">This draft was dropped.</p> : null}
      {open && d.sensitive && d.mine ? <p className="muted small">This one can&apos;t be added here. Finish it on the Timeline.</p> : null}
      {open && d.can_add ? <PersonPicker label="Who is it about?" multiple valueKey="person_id" includeDeceased value={about} onChange={setAbout} /> : null}
      {open && d.can_add ? (
        <fieldset className="ai-privacy">
          <legend>Who can see it?</legend>
          {d.privacy_options.map((o) => (
            <label key={o.id} className={privacy === o.id ? "on" : ""}>
              <input type="radio" name={`vis-${d.id}`} checked={privacy === o.id} onChange={() => setPrivacy(o.id)} /> {o.label}
            </label>
          ))}
          <div className="ai-actions">
            <Button disabled={!privacy || busy || (privacy === "restricted" && !about.length)} onClick={() => void run("add", { privacy, people_ids: about })}>Add to the timeline</Button>
            <Button variant="secondary" disabled={busy} onClick={() => void run("drop", {})}>Drop this draft</Button>
          </div>
        </fieldset>
      ) : null}
      {open && !d.mine ? (
        suggesting ? (
          <div className="ai-actions">
            <textarea aria-label="What should change?" value={text} maxLength={500} onChange={(e) => setText(e.target.value)} />
            <Button disabled={!text.trim() || busy} onClick={() => void run("suggest", { text })}>Send suggestion</Button>
          </div>
        ) : <Button variant="secondary" size="small" onClick={() => setSuggesting(true)}>Suggest a change</Button>
      ) : null}
    </div>
  );
}
