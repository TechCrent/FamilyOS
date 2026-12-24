"use client";

import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { TELL_MORE, useAssistantStatus } from "@/components/AssistantAnswer";
import { AskBox, AskWorking } from "@/components/assistant/AskBox";
import { Activity } from "@/components/assistant/Activity";
import { Briefing } from "@/components/assistant/Briefing";
import { ChatMessages } from "@/components/assistant/ChatMessages";
import { KeptQuestions } from "@/components/assistant/Later";
import { Memory } from "@/components/assistant/Memory";
import { Preferences } from "@/components/assistant/Preferences";
import type { Conversation, Job } from "@/components/assistant/types";
import { assistantApi as api, said, useAsk } from "@/components/assistant/useAsk";
import { askConfirm } from "@/components/ui/ask";
import { ListDetail } from "@/components/ui/ListDetail";
import { PageHeader } from "@/components/ui/PageHeader";
import { RecordList } from "@/components/ui/RecordList";
import { Part, Split } from "@/components/ui/Split";
import { formatRelative } from "@/lib/format";

type Summary = { id: string; title: string; updated_at: string; kind?: "chat" | "action"; outcome?: string };

/**
 * Asking FamilyAI from the console: past chats beside the open one, with follow-ups. It
 * does all the phone's assistant does that needs no phone, and every action is confirmed by hand
 * (ADR 0004 A13).
 */
export default function AskPage() {
  return <Suspense fallback={null}><Ask /></Suspense>;
}

function Ask() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const openId = params.get("id");
  const wantsMore = params.get("more") === "1";
  const jobId = params.get("job"); // from the notice that an answer is ready
  const briefingId = params.get("briefing"); // from the notice that an answer is ready
  const status = useAssistantStatus();
  const [chats, setChats] = useState<Summary[] | null>(null);
  const [chat, setChat] = useState<Conversation | null>(null);
  const shown = useRef<string | null>(null); // the chat whose answer is on screen already
  const asked = useRef(false); // the breakdown asked for from the palette, once
  const end = useRef<HTMLDivElement>(null);

  const load = useCallback(() => {
    api<Summary[]>("conversations/").then(setChats).catch(() => setChats([]));
  }, []);
  useEffect(load, [load]);

  const { question, setQuestion, pending, note, error, setError, ask, stop } = useAsk(useCallback((res: Conversation, before: string | null) => {
    shown.current = res.id;
    setChat(res);
    if (res.id !== before) router.replace(`${pathname}?id=${res.id}`, { scroll: false });
    load();
  }, [load, pathname, router]));

  useEffect(() => {
    if (!openId) {
      shown.current = null;
      setChat(null);
      return;
    }
    if (shown.current === openId) return;
    let live = true;
    setChat(null);
    api<Conversation>(`conversations/${openId}/`).then((c) => {
      if (!live) return;
      shown.current = c.id;
      setChat(c);
      if (wantsMore && !asked.current) {
        asked.current = true;
        router.replace(`${pathname}?id=${c.id}`, { scroll: false }); // so a refresh doesn't ask again
        void ask(TELL_MORE, c.id);
      }
    }).catch((err) => { if (live) setError(said(err, "Couldn't open that chat")); });
    return () => { live = false; };
  }, [openId, wantsMore, ask, pathname, router, setError]);

  useEffect(() => {
    if (!jobId) return;
    api<Job>(`jobs/${encodeURIComponent(jobId)}/`).then((j) => {
      router.replace(`${pathname}?id=${j.conversation}`, { scroll: false });
      return api(`jobs/${j.id}/seen/`, { method: "POST", body: "{}" });
    }).catch((err) => setError(said(err, "Couldn't open that answer")));
  }, [jobId, pathname, router, setError]);

  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [chat?.messages.length, pending]);

  function open(id: string | null) {
    stop();
    setError(null);
    router.push(id ? `${pathname}?id=${id}` : pathname, { scroll: false });
  }

  async function remove() {
    if (!chat || !(await askConfirm("Delete this chat? This can't be undone.", { title: "Delete chat?", confirmLabel: "Delete", destructive: true }))) return;
    try {
      await api(`conversations/${chat.id}/`, { method: "DELETE" });
      load();
      open(null);
    } catch (err) {
      setError(said(err, "Couldn't delete"));
    }
  }

  const ready = Boolean(status?.available);
  const box = (
    <AskBox value={question} onChange={setQuestion} onSend={() => void ask(question, openId)} onStop={stop}
      ready={ready} busy={pending !== null} followUp={Boolean(openId)} />
  );
  const working = pending !== null ? <AskWorking question={pending} note={note} /> : null;
  const problem = error ? <p className="notice notice-error" role="alert">{error}</p> : null;

  return (
    <div>
      <PageHeader title="Ask FamilyAI" intro="Ask about the family's records, or ask for something to be done. You confirm every action yourself."
        action={openId ? <button type="button" className="ui-btn secondary" onClick={() => open(null)}>New chat</button> : undefined} />
      {status && !ready ? <p className="notice" role="status">{status.label}. {status.detail}</p> : null}
      <Split label="FamilyAI" kind="pill" param="view">
      <Part label="Chats">
      <ListDetail open={Boolean(openId)} onBack={() => open(null)} backLabel="Back to your chats"
        list={(
          <>
            {!openId ? (
              <div className="ask-new">
                {problem}
                {working}
                {box}
                <KeptQuestions kept={status?.later || []} onAsk={(q) => void ask(q, null)} />
                {pending === null && ready ? (
                  <div className="assistant-links">
                    {(status?.suggested || []).map((q) => (
                      <button key={q} type="button" className="ui-btn secondary small" onClick={() => void ask(q, null)}>{q}</button>
                    ))}
                  </div>
                ) : null}
              </div>
            ) : null}
            <h2 style={{ fontSize: "var(--fs-section)" }}>Chats</h2>
            {chats === null ? <p className="muted" role="status">Loading</p> : (
              <RecordList label="Chats" selectedId={openId} onOpen={open}
                empty="No chats yet. Each is kept for 30 days after its last question."
                items={chats.map((c) => ({ id: c.id, title: c.title, aside: c.outcome || formatRelative(c.updated_at) }))} />
            )}
          </>
        )}
        detail={(
          <div className="ask-chat">
            {chat ? (
              <ChatMessages chat={chat} canAsk={pending === null && ready} onAsk={(q) => void ask(q, chat.id)} onOpen={(href) => router.push(href)}
                onChat={(change) => setChat((now) => now && change(now))} />
            ) : !error ? <p className="muted" role="status">Loading</p> : null}
            {working}
            {problem}
            <div ref={end} />
            {box}
            {chat ? <div><button type="button" className="ui-btn quiet small" onClick={() => void remove()}>Delete this chat</button></div> : null}
          </div>
        )}
        placeholder="Open a chat to carry on with it." />
      </Part>
      <Part label="Activity"><Activity onOpen={(href) => router.push(href)} /></Part>
      <Part label="Memory"><Memory /></Part>
      <Part label="Briefing"><Briefing asked={briefingId} onOpen={(href) => router.push(href)} /></Part>
      <Part label="Settings"><Preferences onCleared={() => { load(); open(null); }} /></Part>
      </Split>
    </div>
  );
}
