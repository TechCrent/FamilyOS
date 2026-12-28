"use client";

import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { History, Maximize2, SquarePen, X } from "lucide-react";
import { useAssistantStatus } from "@/components/AssistantAnswer";
import { AiMark } from "@/components/brand/Mark";
import { AskBox, AskWorking } from "./AskBox";
import { askContext, screenOf } from "@/lib/screen";
import { useEvery } from "@/lib/useEvery";
import { ChatList } from "./ChatList";
import { ChatMessages } from "./ChatMessages";
import { KeptQuestions } from "./Later";
import type { Conversation, Job } from "./types";
import { JOB_EVENT, assistantApi, useAsk } from "./useAsk";

const FULL_PAGE = "/command-centre/ask";
const here = () => askContext(window.location.pathname, window.location.search);

/**
 * FamilyAI from any page: a floating button that opens a small chat, which stays as you move between pages. The same
 * chats as the Ask page, which "Open full page" goes to. Not shown on the Ask page itself.
 *
 * Opened on another screen, it shows the chat last asked in on that screen, or else the latest one, at its newest
 * message; any other chat is under Chats.
 */
export function AskPopup() {
  const router = useRouter();
  const pathname = usePathname();
  const [state, setState] = useState<"shut" | "open" | "closing">("shut");
  const status = useAssistantStatus(state === "open");
  const [chat, setChat] = useState<Conversation | null>(null);
  const [view, setView] = useState<"chat" | "list">("chat");
  const [finding, setFinding] = useState(false);
  const shownFor = useRef<string | null>(null); // the screen whose chat is showing
  const search = useRef(0); // only the newest look-up may show its chat
  /** Show a chat (or a new one) as this screen's, over anything still being looked up. */
  const show = useCallback((c: Conversation | null) => {
    search.current += 1;
    shownFor.current = screenOf(window.location.pathname);
    setFinding(false);
    setView("chat");
    setChat(c);
  }, []);
  const { question, setQuestion, pending, note, error, setError, ask, stop } = useAsk(show, here);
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

  /** The button: this screen's chat, unless it is showing already or a question is being answered. */
  async function openUp() {
    setState("open");
    const screen = screenOf(pathname);
    if (shownFor.current === screen || pending !== null) return;
    const mine = (search.current += 1);
    setError(null);
    setView("chat");
    setChat(null);
    setFinding(true);
    try {
      const { conversation } = await assistantApi<{ conversation: Conversation | null }>(`conversations/last/?screen=${encodeURIComponent(screen)}`);
      if (mine === search.current) show(conversation);
    } catch {
      if (mine === search.current) setFinding(false); // a new chat instead; opening it again tries once more
    }
  }
  async function openChat(id: string) {
    const mine = (search.current += 1);
    setError(null);
    try {
      const c = await assistantApi<Conversation>(`conversations/${id}/`);
      if (mine === search.current) show(c);
    } catch {
      setError("Couldn't open that chat. Try again.");
    }
  }
  function send(q: string, id: string | null) {
    search.current += 1;
    setFinding(false);
    setView("chat");
    void ask(q, id);
  }

  async function openAnswer(done: Job) {
    setState("open");
    try {
      show(await assistantApi<Conversation>(`conversations/${done.conversation}/`));
      await assistantApi(`jobs/${done.id}/seen/`, { method: "POST", body: "{}" });
      setJob(null);
    } catch {
      setError("Couldn't open the answer. Try again.");
    }
  }

  useEffect(() => { if (state === "open" && ready && pending === null) box.current?.focus({ preventScroll: true }); }, [state, ready, pending]);
  // Opened again, or another chat: straight to its newest message. A new message in it: glide down.
  const open = state === "open";
  useEffect(() => { if (open && view === "chat") end.current?.scrollIntoView({ block: "end" }); }, [open, view, chat?.id]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end", behavior: "smooth" }); }, [chat?.messages.length, pending, error]);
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
    show(null);
    setError(null);
    box.current?.focus();
  }

  if (onAskPage) return null;
  return (
    <>
      <button ref={fab} type="button" className={["ai-fab", state === "open" ? "away" : "", job ? (finished ? "ready" : "working") : ""].filter(Boolean).join(" ")}
        aria-label={finished ? "Your answer is ready" : job ? "FamilyAI is working. Open it" : "Ask FamilyAI"} title={finished ? "Your answer is ready" : "Ask FamilyAI"}
        aria-expanded={state === "open"} onClick={() => { if (job && finished && pending === null) void openAnswer(job); else void openUp(); }}>
        <AiMark size={36} />
      </button>
      {state !== "shut" ? (
        <section className={state === "closing" ? "ai-pop closing" : "ai-pop"} role="dialog" aria-label="FamilyAI"
          onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } }}>
          <header className="ai-pop-head">
            <p className="ai-pop-name"><AiMark size={24} />FamilyAI</p>
            <button type="button" className="ui-icon-btn" aria-label="Chats" title="Chats" aria-pressed={view === "list"} disabled={pending !== null}
              onClick={() => { setError(null); setView((now) => (now === "list" ? "chat" : "list")); }}><History size={17} aria-hidden="true" /></button>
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
            {view === "list" ? <ChatList openId={chat?.id ?? null} onOpen={(id) => void openChat(id)} /> : null}
            {finding ? <p className="muted" role="status">Loading</p> : null}
            {view === "chat" && !finding && !chat && pending === null && ready ? (
              <div className="ai-pop-start">
                <AiMark size={56} />
                <p>What can I do for you?</p>
                <KeptQuestions kept={status?.later || []} onAsk={(q) => send(q, null)} />
                <div className="assistant-links">
                  {(status?.suggested || []).slice(0, 3).map((q) => (
                    <button key={q} type="button" className="ui-btn secondary small" onClick={() => send(q, null)}>{q}</button>
                  ))}
                </div>
              </div>
            ) : null}
            {chat && view === "chat" ? (
              <ChatMessages chat={chat} canAsk={pending === null && ready} onAsk={(q) => send(q, chat.id)} onOpen={go}
                onChat={(change) => setChat((now) => now && change(now))} />
            ) : null}
            {pending !== null ? <AskWorking question={pending} note={note} /> : null}
            {error ? <p className="notice notice-error" role="alert">{error}</p> : null}
            <div ref={end} />
          </div>
          <AskBox ref={box} value={question} onChange={setQuestion} onSend={() => send(question, chat?.id ?? null)} onStop={stop}
            ready={ready} busy={pending !== null} followUp={Boolean(chat)} />
        </section>
      ) : null}
    </>
  );
}
