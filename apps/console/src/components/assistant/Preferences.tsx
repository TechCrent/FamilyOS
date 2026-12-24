"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Checkbox } from "@/components/ui/Checkbox";
import { askConfirm } from "@/components/ui/ask";
import { formatDate } from "@/lib/format";
import { forgetKept } from "./Later";
import type { Kept } from "./types";
import { assistantApi, said } from "./useAsk";

type Usage = { month: { used_percent: number; refreshes: string }; day: { used: number; limit: number }; later: Kept[] };

function Bar({ label, percent, note }: { label: string; percent: number; note: string }) {
  const p = Math.min(100, Math.max(0, percent));
  return (
    <div className="ai-bar">
      <p><strong>{label}</strong><span className="muted small">{note}</span></p>
      <div role="progressbar" aria-label={label} aria-valuenow={p} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${p}%` }} /></div>
    </div>
  );
}

/** Whether it may do things here, how much of the month is used, and clearing the console's chats. */
export function Preferences({ onCleared }: { onCleared: () => void }) {
  const [acts, setActs] = useState<boolean | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    Promise.all([assistantApi<{ actions_enabled: boolean }>("status/"), assistantApi<Usage>("usage/me/")])
      .then(([s, u]) => { setActs(s.actions_enabled); setUsage(u); }).catch((err) => setError(said(err, "Couldn't load the settings")));
  }, []);

  async function run(work: () => Promise<void>) {
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(said(err, "That didn't work. Try again."));
    }
  }
  async function clear() {
    if (!(await askConfirm("Every chat here goes, with its activity. What was made stays.", { title: "Delete all chats?", confirmLabel: "Delete all", destructive: true }))) return;
    await run(async () => { await assistantApi("conversations/", { method: "DELETE" }); onCleared(); });
  }

  const problem = error ? <p className="notice notice-error" role="alert">{error}</p> : null;
  if (acts === null || !usage) return problem || <p className="muted" role="status">Loading</p>;
  return (
    <div className="ai-settings">
      {problem}
      <div>
        <Checkbox label="Let FamilyAI do things" checked={acts} onChange={(e) => {
          const on = e.target.checked;
          void run(async () => setActs((await assistantApi<{ actions_enabled: boolean }>("me/", { method: "PUT", body: JSON.stringify({ actions_enabled: on }) })).actions_enabled));
        }} />
        <p className="muted small">You confirm every action yourself.</p>
      </div>
      <h2>Usage</h2>
      <Bar label="This month" percent={usage.month.used_percent} note={`${usage.month.used_percent}% of the family's limit. Starts again ${formatDate(usage.month.refreshes)}.`} />
      <Bar label="Last 24 hours" percent={(usage.day.used / usage.day.limit) * 100} note={`${usage.day.used} of ${usage.day.limit} questions`} />
      {usage.later.length ? (
        <>
          <h2>Kept for later</h2>
          <ul className="ai-list tight">
            {usage.later.map((k) => (
              <li key={k.id} className="ai-row">
                <span>{k.question}<small className="muted">{formatDate(k.remind_at)}</small></span>
                <button type="button" className="ui-btn quiet small" onClick={() => void run(async () => {
                  await forgetKept(k.id);
                  setUsage((u) => u && { ...u, later: u.later.filter((x) => x.id !== k.id) });
                })}>Remove</button>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      <h2>Chats</h2>
      <div><Button type="button" size="small" variant="destructive" onClick={() => void clear()}>Delete all chats</Button></div>
    </div>
  );
}
