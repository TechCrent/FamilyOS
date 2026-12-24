"use client";

import { useState } from "react";
import { formatDate } from "@/lib/format";
import type { Kept } from "./types";
import { assistantApi, said } from "./useAsk";

/** Keeps a question until the monthly limit starts again, with a reminder. */
export function LaterButton({ question, label }: { question: string; label: string }) {
  const [kept, setKept] = useState<Kept | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (kept) return <p className="muted" role="status">You&apos;ll be reminded on {formatDate(kept.remind_at)}.</p>;
  return (
    <div>
      <button type="button" className="ui-btn secondary small" onClick={() => {
        assistantApi<Kept>("usage/later/", { method: "POST", body: JSON.stringify({ question }) })
          .then(setKept).catch((err) => setError(said(err, "The reminder wasn't set. Try again.")));
      }}>{label}</button>
      {error ? <p className="ui-error" role="alert">{error}</p> : null}
    </div>
  );
}

export const forgetKept = (id: string) => assistantApi(`usage/later/?id=${id}`, { method: "DELETE" });

/** Questions kept until now, ready to ask again. */
export function KeptQuestions({ kept, onAsk }: { kept: Kept[]; onAsk: (question: string) => void }) {
  const [gone, setGone] = useState<string[]>([]);
  const left = kept.filter((k) => !gone.includes(k.id));
  if (!left.length) return null;
  const drop = (k: Kept) => {
    setGone((g) => [...g, k.id]);
    forgetKept(k.id).catch(() => undefined);
  };
  return (
    <section className="ai-card" aria-label="Questions you kept">
      <p className="ai-card-title">You wanted to ask</p>
      {left.map((k) => (
        <div key={k.id} className="ai-row">
          <span>{k.question}</span>
          <button type="button" className="ui-btn small" onClick={() => { drop(k); onAsk(k.question); }}>Ask now</button>
          <button type="button" className="ui-btn quiet small" onClick={() => drop(k)}>Remove</button>
        </div>
      ))}
    </section>
  );
}
