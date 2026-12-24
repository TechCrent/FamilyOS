"use client";

import { AssistantAnswer, TELL_MORE } from "@/components/AssistantAnswer";
import { ActionCardView } from "./ActionCardView";
import { JobView } from "./JobView";
import { LaterButton } from "./Later";
import { TaskCardView } from "./TaskCardView";
import type { Conversation, Message } from "./types";

/** A chat's questions and answers, with what FamilyAI prepared under each: cards, plans and background work. */
export function ChatMessages({ chat, canAsk, onChat, onAsk, onOpen }: {
  chat: Conversation; canAsk: boolean;
  onChat: (change: (now: Conversation) => Conversation) => void;
  onAsk: (question: string) => void; onOpen: (href: string) => void;
}) {
  const last = chat.messages[chat.messages.length - 1];
  const patch = (id: string, change: (m: Message) => Message) =>
    onChat((now) => ({ ...now, messages: now.messages.map((m) => (m.id === id ? change(m) : m)) }));
  return chat.messages.map((m, i) => {
    if (m.role === "question") return <p key={m.id} className="ask-question">{m.text}</p>;
    const later = m.suggestions.find((s) => s.area === "usage_later");
    const asked = chat.messages[i - 1];
    return (
      <div key={m.id} className="ask-answer">
        <AssistantAnswer parts={m.parts} sources={m.sources} suggestions={m.suggestions} pictures={m.pictures} chat={chat.id} checked={m.checked} offer={m.offer}
          onMore={m === last && canAsk ? () => onAsk(TELL_MORE) : undefined} onOpen={onOpen} />
        {later && asked?.role === "question" ? <LaterButton question={asked.text} label={later.label} /> : null}
        {(m.cards || []).map((c) => (
          <ActionCardView key={c.id} card={c} onOpen={onOpen}
            onChange={(next) => patch(m.id, (x) => ({ ...x, cards: x.cards?.map((y) => (y.id === next.id ? next : y)) }))} />
        ))}
        {(m.tasks || []).map((t) => (
          <TaskCardView key={t.id} task={t} onOpen={onOpen}
            onChange={(next) => patch(m.id, (x) => ({ ...x, tasks: x.tasks?.map((y) => (y.id === next.id ? next : y)) }))} />
        ))}
        {m.job ? <JobView job={m.job} onAnswer={(c) => onChat((now) => (now.id === c.id ? c : now))} /> : null}
      </div>
    );
  });
}
