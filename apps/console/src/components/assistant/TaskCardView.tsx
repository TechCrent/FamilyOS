"use client";

import { useState } from "react";
import { Check, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { useEvery } from "@/lib/useEvery";
import { ActionCardView } from "./ActionCardView";
import { EditPlan } from "./EditCard";
import type { AssistantTask } from "./types";
import { assistantApi, said } from "./useAsk";

/** A request that takes several steps. Starting the plan isn't agreeing to its steps: each change shows its own card. */
export function TaskCardView({ task, onChange, onOpen }: {
  task: AssistantTask; onChange: (next: AssistantTask) => void; onOpen: (href: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const live = task.status === "running" || task.status === "waiting";
  const look = () => assistantApi<AssistantTask>(`tasks/${task.id}/`).then(onChange).catch(() => undefined);
  useEvery(() => { if (live) void look(); }, task.status === "running" ? 3000 : 10_000);

  async function act(what: "start" | "cancel") {
    setBusy(true);
    setError(null);
    try {
      onChange(await assistantApi<AssistantTask>(`tasks/${task.id}/${what}/`, { method: "POST", body: "{}" }));
    } catch (err) {
      setError(said(err, "That didn't work. Try again."));
    } finally {
      setBusy(false);
    }
  }

  if (task.can_start && editing) return <EditPlan task={task} onChange={onChange} onClose={() => setEditing(false)} />;
  return (
    <section className={task.can_start || live ? "ai-card waiting" : "ai-card"} aria-label={task.goal}>
      <p className="ai-card-title">{task.goal}</p>
      <ol className="ai-steps">
        {task.steps.map((s) => (
          <li key={s.n} className={s.status}>
            <span className="ai-step-mark" aria-hidden="true">{s.status === "done" ? <Check size={13} /> : s.status === "failed" ? <X size={13} /> : s.n}</span>
            <div>
              <p>{s.text}</p>
              {task.status !== "planned" && s.status !== "pending" ? <p className="muted small">{s.result || s.status_label}</p> : null}
              {s.cards.map((c) => <ActionCardView key={c.id} card={c} onOpen={onOpen} onChange={() => void look()} />)}
            </div>
          </li>
        ))}
      </ol>
      {task.stop_reason ? <p>{task.stop_reason}</p> : null}
      {error ? <p className="ui-error" role="alert">{error}</p> : null}
      {task.can_start ? (
        <div className="ai-card-do">
          <Button type="button" disabled={busy} onClick={() => void act("start")}>Start</Button>
          <Button type="button" variant="secondary" disabled={busy} onClick={() => void act("cancel")}>Cancel</Button>
          <button type="button" className="ui-btn quiet" disabled={busy} onClick={() => setEditing(true)}>Edit</button>
        </div>
      ) : (
        <div className="ai-card-end" role="status">
          <span>{task.status_label}</span>
          {task.can_cancel ? <button type="button" className="ui-btn quiet small" disabled={busy} onClick={() => void act("cancel")}>Cancel the task</button> : null}
        </div>
      )}
    </section>
  );
}
