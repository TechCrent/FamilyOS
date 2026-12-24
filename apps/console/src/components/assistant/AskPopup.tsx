"use client";

import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Maximize2, SquarePen, X } from "lucide-react";
import { useAssistantStatus } from "@/components/AssistantAnswer";
import { AiMark } from "@/components/brand/Mark";
import { AskBox, AskWorking } from "./AskBox";
import { useEvery } from "@/lib/useEvery";
import { ChatMessages } from "./ChatMessages";
import { KeptQuestions } from "./Later";
import type { Conversation, Job } from "./types";
import { JOB_EVENT, assistantApi, useAsk } from "./useAsk";

const FULL_PAGE = "/command-centre/ask";

/**
 * FamilyAI from any page: a floating button that opens a small chat, which stays as you move between pages. The same
 * chats as the Ask page, which "Open full page" goes to. Not shown on the Ask page itself.
 */
export function AskPopup() {
  const router = useRouter();
  const pathname = usePathname();
  const [state, setState] = useState<"shut" | "open" | "closing">("shut");
  const status = useAssistantStatus(state === "open");
  const [chat, setChat] = useState<Conversation | null>(null);
  const { question, setQuestion, pending, note, error, setError, ask, stop } = useAsk(useCallback((c: Conversation) => setChat(c), []));
  const box = useRef<HTMLTextAreaElement>(null);
  const fab = useRef<HTMLButtonElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const ready = Boolean(status?.available);
  const onAskPage = pathname.startsWith(FULL_PAGE);
  // Work in the background shows on the button wherever you are, and one click opens its answer.
  const [job, setJob] = useState<Job | null>(null);
  const look = useCallback(() => {
    assistantApi<{ job: Job | null }>("jobs/current/").then((d) => setJob(d.job)).catch(() => undefined);
  }, []);
  useEffect(() => {
    look();
    window.addEventListener(JOB_EVENT, look);
    return () => window.removeEventListener(JOB_EVENT, look);
  }, [look]);
  useEvery(() => { if (job?.status === "running") look(); }, 4000);
  const finished = job !== null && job.status !== "running";

  async function openAnswer(done: Job) {
    setState("open");
    try {
      setChat(await assistantApi<Conversation>(`conversations/${done.conversation}/`));
      await assistantApi(`jobs/${done.id}/seen/`, { method: "POST", body: "{}" });
      setJob(null);
    } catch {
      setError("Couldn't open the answer. Try again.");
    }
  }

  useEffect(() => { if (state === "open" && ready && pending === null) box.current?.focus({ preventScroll: true }); }, [state, ready, pending]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end", behavior: "smooth" }); }, [chat?.id, chat?.messages.length, pending, error]);
  useEffect(() => {
    if (state !== "closing") return;
    const t = window.setTimeout(() => setState("shut"), 160); // the length of ai-close
    return () => window.clearTimeout(t);
  }, [state]);

  function close() {
    setState("closing");
    fab.current?.focus({ preventScroll: true });
  }
  function go(href: string) {
    router.push(href);
    // It would cover the page just opened: all of a small screen, or Send on a message it prepared.
    if (window.matchMedia("(max-width: 719px)").matches || href.startsWith("/command-centre/messages")) setState("closing");
  }
  function openFullPage() {
    router.push(chat ? `${FULL_PAGE}?id=${chat.id}` : FULL_PAGE);
    setState("shut");
  }
  function startAgain() {
    stop();
    setChat(null);
    setError(null);
    box.current?.focus();
  }

  if (onAskPage) return null;
  return (
    <>
      <button ref={fab} type="button" className={["ai-fab", state === "open" ? "away" : "", job ? (finished ? "ready" : "working") : ""].filter(Boolean).join(" ")}
        aria-label={finished ? "Your answer is ready" : job ? "FamilyAI is working. Open it" : "Ask FamilyAI"} title={finished ? "Your answer is ready" : "Ask FamilyAI"}
        aria-expanded={state === "open"} onClick={() => { if (job && finished && pending === null) void openAnswer(job); else setState("open"); }}>
        <AiMark size={36} />
      </button>
      {state !== "shut" ? (
        <section className={state === "closing" ? "ai-pop closing" : "ai-pop"} role="dialog" aria-label="FamilyAI"
          onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } }}>
          <header className="ai-pop-head">
            <p className="ai-pop-name"><AiMark size={24} />FamilyAI</p>
            {chat ? (
              <button type="button" className="ui-icon-btn" aria-label="New chat" title="New chat" onClick={startAgain}><SquarePen size={17} aria-hidden="true" /></button>
            ) : null}
            <button type="button" className="ui-icon-btn" aria-label="Open full page" title="Open full page" disabled={pending !== null} onClick={openFullPage}>
              <Maximize2 size={16} aria-hidden="true" />
            </button>
            <button type="button" className="ui-icon-btn" aria-label="Close" title="Close" onClick={close}><X size={18} aria-hidden="true" /></button>
          </header>
          <div className="ai-pop-body">
            {status && !ready ? <p className="notice" role="status">{status.label}. {status.detail}</p> : null}
            {!chat && pending === null && ready ? (
              <div className="ai-pop-start">
                <AiMark size={56} />
                <p>What can I do for you?</p>
                <KeptQuestions kept={status?.later || []} onAsk={(q) => void ask(q, null)} />
                <div className="assistant-links">
                  {(status?.suggested || []).slice(0, 3).map((q) => (
                    <button key={q} type="button" className="ui-btn secondary small" onClick={() => void ask(q, null)}>{q}</button>
                  ))}
                </div>
              </div>
            ) : null}
            {chat ? (
              <ChatMessages chat={chat} canAsk={pending === null && ready} onAsk={(q) => void ask(q, chat.id)} onOpen={go}
                onChat={(change) => setChat((now) => now && change(now))} />
            ) : null}
            {pending !== null ? <AskWorking question={pending} note={note} /> : null}
            {error ? <p className="notice notice-error" role="alert">{error}</p> : null}
            <div ref={end} />
          </div>
          <AskBox ref={box} value={question} onChange={setQuestion} onSend={() => void ask(question, chat?.id ?? null)} onStop={stop}
            ready={ready} busy={pending !== null} followUp={Boolean(chat)} />
        </section>
      ) : null}
    </>
  );
}
