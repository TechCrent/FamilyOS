"use client";

import { useState } from "react";
import { AiMark } from "@/components/brand/Mark";
import { Button } from "@/components/ui/Button";
import { useEvery } from "@/lib/useEvery";
import type { Conversation, Job } from "./types";
import { JOB_EVENT, assistantApi, said } from "./useAsk";

/** Under an answer that said it would take long: do it in the background, or not. The answer follows in the same chat. */
export function JobView({ job: given, onAnswer }: { job: Job; onAnswer: (chat: Conversation) => void }) {
  const [own, setOwn] = useState<Job | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const job = own ?? given;

  async function look() {
    const next = await assistantApi<Job>(`jobs/${job.id}/`);
    if (next.status === "done") {
      onAnswer(await assistantApi<Conversation>(`conversations/${next.conversation}/`));
      await assistantApi(`jobs/${job.id}/seen/`, { method: "POST", body: "{}" });
      window.dispatchEvent(new Event(JOB_EVENT));
    }
    setOwn(next);
  }
  useEvery(() => { if (job.status === "running") look().catch(() => undefined); }, 3000);

  async function act(what: "start" | "cancel") {
    setBusy(true);
    setError(null);
    try {
      setOwn(await assistantApi<Job>(`jobs/${job.id}/${what}/`, { method: "POST", body: "{}" }));
      window.dispatchEvent(new Event(JOB_EVENT));
    } catch (err) {
      setError(said(err, "That didn't work. Try again."));
    } finally {
      setBusy(false);
    }
  }

  const problem = error ? <p className="ui-error" role="alert">{error}</p> : null;
  if (job.status === "offered") {
    return (
      <div>
        <div className="ai-card-do">
          <Button type="button" size="small" disabled={busy} onClick={() => void act("start")}>Do it in the background</Button>
          <Button type="button" size="small" variant="secondary" disabled={busy} onClick={() => void act("cancel")}>Cancel</Button>
        </div>
        {problem}
      </div>
    );
  }
  if (job.status === "cancelled") return <p className="muted small">Cancelled</p>;
  if (job.status === "stopped") return <p>{job.reason}</p>;
  if (job.status !== "running") return null;
  return (
    <div>
      <p className="ask-thinking" role="status"><AiMark size={20} /><span>{job.note || "Working on it"}</span></p>
      <button type="button" className="ui-btn quiet small" disabled={busy} onClick={() => void act("cancel")}>Cancel</button>
      {problem}
    </div>
  );
}
