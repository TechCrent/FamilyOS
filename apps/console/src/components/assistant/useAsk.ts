"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { plainError } from "@/lib/plainError";
import type { AskContext } from "@/lib/screen";
import type { Conversation } from "./types";

/** Background work was started, stopped or read: the popup's button looks again. */
export const JOB_EVENT = "fos:ai-job";

export const assistantApi = <T,>(path: string, init: RequestInit = {}) =>
  apiFetch<T>(`/assistant/${path}`, { token: getToken(), familyGroupId: getFamilyGroupId(), ...init });
export const said = (err: unknown, otherwise: string) => plainError(err, otherwise);

/**
 * Asking FamilyAI one question at a time, for the Ask page and the popup alike: the question being answered, what it
 * is looking at, Stop, and the question back in the box when there is no answer. `where`: the screen it is asked on.
 */
export function useAsk(onAnswer: (chat: Conversation, before: string | null) => void, where?: () => AskContext) {
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [notes, setNotes] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const run = useRef<{ progress: string; stopped: boolean; abort: AbortController } | null>(null);

  /** Leaving a question that is still being answered (another chat, another page) stops it, as Stop does. */
  const stop = useCallback((): void => {
    const r = run.current;
    if (!r || r.stopped) return;
    r.stopped = true;
    r.abort.abort();
    void assistantApi(`progress/${r.progress}/`, { method: "DELETE" }).catch(() => undefined);
  }, []);
  useEffect(() => stop, [stop]);

  const ask = useCallback(async (text: string, conversation: string | null) => {
    const q = text.trim();
    if (run.current || q.length < (conversation ? 1 : 3)) return;
    const mine = { progress: crypto.randomUUID(), stopped: false, abort: new AbortController() };
    run.current = mine;
    setError(null);
    setPending(q);
    setNotes([]);
    setQuestion("");
    const timer = setInterval(() => {
      assistantApi<{ notes: string[] }>(`progress/${mine.progress}/`)
        .then((d) => { if (run.current === mine) setNotes(d.notes || []); }).catch(() => undefined);
    }, 1500);
    try {
      const res = await assistantApi<Conversation | { stopped: true }>("ask/", {
        method: "POST", body: JSON.stringify({ question: q, conversation: conversation ?? undefined, progress: mine.progress, context: where?.() }), signal: mine.abort.signal,
      });
      if (mine.stopped || "stopped" in res) {
        setQuestion((now) => now || q);
        return;
      }
      onAnswer(res, conversation);
      if (res.messages.some((m) => m.job?.status === "running")) window.dispatchEvent(new Event(JOB_EVENT));
    } catch (err) {
      setQuestion((now) => now || q); // not answered: back in the box, to try again
      if (!mine.stopped) setError(said(err, "FamilyAI couldn't answer. Try again."));
    } finally {
      clearInterval(timer);
      run.current = null;
      setPending(null);
    }
  }, [onAnswer, where]);

  return { question, setQuestion, pending, note: notes[notes.length - 1] || "Thinking", error, setError, ask, stop };
}
