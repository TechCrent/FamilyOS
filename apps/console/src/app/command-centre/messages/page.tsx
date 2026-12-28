"use client";

import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, Bookmark, Pin, Search, Users, X } from "lucide-react";
import { RecordDocuments } from "@/components/RecordDocuments";
import { TypingLine, dayLabel } from "./media";
import { AiMessage } from "./AiMessage";
import { SavedMessages } from "./SavedMessages";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken, getUsername } from "@/lib/session";
import { askConfirm, askForm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { list, text } from "@/components/ui/FormDialog";
import { useOpenRecord } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { LocalPages } from "@/components/ui/Pager";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { PersonPicker } from "@/components/ui/PersonPicker";
import { DRAFT_EVENT } from "@/lib/draft";
import { formatDateTime, formatRelative, labelFor } from "@/lib/format";
import { GroupSettings, editGroupInfo } from "./GroupSettings";
import { Composer, ConversationSearch, MessageItem, ReportsPanel, ScheduledPosts, adminActions, initials, usePinned, type Msg } from "./parts";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { TabStrip } from "@/components/ui/TabStrip";
import { addEach, usePersonNames } from "@/lib/addMany";

type Conversation = {
  id: string;
  kind: "direct" | "group";
  title: string;
  status: string;
  my_role: string;
  unread: number;
  category?: string;
  /** The console reads this conversation without being in it. */
  observer?: boolean;
  public?: boolean;
  posting_policy?: string;
  /** The group's rule: new members may see earlier messages (then the adder chooses). */
  history_visible_to_new_members?: boolean;
  can_post?: boolean;
  /** FamilyAI can be asked here with @ai. */
  ai_available?: boolean;
  /** May use @everyone here (the group's setting). */
  can_mention_everyone?: boolean;
  description?: string;
  mention_everyone_policy?: string;
  add_members_policy?: string;
  edit_info_policy?: string;
  can_add_members?: boolean;
  can_edit_info?: boolean;
  /** May remove other people's messages (from the chat's details). */
  can_moderate?: boolean;
  last_message: { author: string | null; body: string; at: string } | null;
};

type Member = { username: string; name: string; role: string; from_now_on?: boolean; can_post?: boolean };

/** A member's name with their role, and "from now on" where the group lets people see earlier messages. */
function memberLabel(m: Member, conv: Conversation) {
  return m.name + (m.role === "admin" ? " (admin)" : "") + (conv.history_visible_to_new_members && m.from_now_on ? " (from now on)" : "");
}

function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}

export default function MessagesPage() {
  const personName = usePersonNames("username");
  const [conversations, setConversations] = useState<Conversation[] | null>(null);
  // The administrator view's filters.
  const [people, setPeople] = usePeopleFilter();
  const [category, setCategory] = useState("");
  const filterQuery = useMemo(() => {
    const q = new URLSearchParams();
    if (people.length) q.set("person", people.join(","));
    if (category) q.set("category", category);
    return q.toString() ? `?${q}` : "";
  }, [people, category]);
  const [selected, setSelected] = useState<Conversation | null>(null);
  const [selectedId, setSelectedId] = useOpenRecord();
  const [messages, setMessages] = useState<Msg[]>([]);
  const [members, setMembers] = useState<Member[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [replyTo, setReplyTo] = useState<Msg | null>(null);
  const [found, setFound] = useState<Msg[] | null>(null);
  // Search across every chat you may read (Part D5).
  const [allQ, setAllQ] = useState("");
  const [allFound, setAllFound] = useState<{ conversation: { id: string; title: string }; message: Msg }[] | null>(null);
  const [savedOpen, setSavedOpen] = useState(false);
  // The message to go to once its chat is open (from a search result or a saved message).
  const [goTo, setGoTo] = useState<string | null>(null);
  const openAt = (conversation: string, message: string | null) => {
    setFound(null);
    setGoTo(message);
    setSelectedId(conversation);
  };

  /** New and changed messages from the live check, merged in time order. */
  const mergeMessages = useCallback((incoming: Msg[]) => {
    if (!incoming.length) return;
    setMessages((cur) => {
      const byId = new Map(cur.map((m) => [m.id, m]));
      for (const m of incoming) byId.set(m.id, m);
      return [...byId.values()].sort((a, b) => a.created_at.localeCompare(b.created_at));
    });
  }, []);

  const loadList = useCallback(() => {
    if (!getToken()) return;
    apiFetch<Conversation[]>(`/messages/conversations/${filterQuery}`, ctx())
      .then(setConversations)
      .catch((err: Error) => setError(err.message));
  }, [filterQuery]);

  const openConversation = useCallback(async (conv: Conversation) => {
    setSelected(conv);
    setError(null);
    try {
      const [m, people, detail] = await Promise.all([
        apiFetch<Msg[]>(`/messages/conversations/${conv.id}/messages/`, ctx()),
        apiFetch<Member[]>(`/messages/conversations/${conv.id}/members/`, ctx()),
        apiFetch<Conversation>(`/messages/conversations/${conv.id}/`, ctx()).catch(() => null),
      ]);
      if (detail) setSelected({ ...conv, ...detail });
      setMessages(m);
      setMembers(people);
      await apiFetch(`/messages/conversations/${conv.id}/read/`, { method: "POST", ...ctx() });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open the conversation");
    }
  }, []);

  useEffect(() => {
    void Promise.resolve().then(loadList);
    window.addEventListener(DRAFT_EVENT, loadList); // FamilyAI may have just started this conversation
    return () => window.removeEventListener(DRAFT_EVENT, loadList);
  }, [loadList]);

  useEffect(() => {
    if (!selectedId) {
      void Promise.resolve().then(() => setSelected(null));
      return;
    }
    if (selected?.id === selectedId) return;
    const conv = conversations?.find((item) => item.id === selectedId);
    if (conv) {
      void Promise.resolve().then(() => {
        setFound(null);
        setReplyTo(null);
        return openConversation(conv);
      });
    }
  }, [selectedId, conversations, selected, openConversation]);

  function opened(conv: Conversation) {
    loadList();
    setConversations((rows) => (rows && rows.some((item) => item.id === conv.id) ? rows : [conv, ...(rows || [])]));
    setSelectedId(conv.id);
  }

  function messageSomeone() {
    void askForm({
      title: "Message someone",
      submitLabel: "Start conversation",
      fields: [{ name: "username", label: "Person", type: "person", valueKey: "username", required: true }],
      onSubmit: async (v) => {
        const conv = await apiFetch<Conversation>("/messages/conversations/direct/", { method: "POST", ...ctx(), body: JSON.stringify({ username: text(v, "username") }) });
        opened(conv);
      },
    });
  }

  function newGroup() {
    void askForm({
      title: "New group",
      submitLabel: "Create group",
      fields: [
        { name: "title", label: "Name", type: "text", required: true },
        { name: "members", label: "People", type: "people", valueKey: "username" },
      ],
      onSubmit: async (v) => {
        const conv = await apiFetch<Conversation>("/messages/conversations/", {
          method: "POST", ...ctx(), body: JSON.stringify({ title: text(v, "title"), members: list(v, "members") }),
        });
        opened(conv);
        setDone("Group created.");
      },
    });
  }

  function addMember() {
    if (!selected) return;
    const conv = selected;
    void askForm({
      title: `Add someone to ${conv.title}`,
      submitLabel: "Add",
      fields: [
        { name: "usernames", label: "People", type: "people", valueKey: "username", required: true, taken: members.map((m) => m.username) },
        // The group's admins allow the choice; Circle people usually start from now on.
        ...(conv.history_visible_to_new_members ? [{ name: "history", label: "Earlier messages", type: "select" as const, defaultValue: "usual",
          help: "Usual: family members see them; Circle people start from now on.", options: [
          { value: "usual", label: "Usual" },
          { value: "share", label: "Share earlier messages" },
          { value: "fresh", label: "Only from now on" },
        ] }] : []),
      ],
      onSubmit: async (v) => {
        const history = text(v, "history");
        const extra = history === "share" ? { share_history: true } : history === "fresh" ? { share_history: false } : {};
        try {
          await addEach("usernames", list(v, "usernames"), personName, (username) =>
            apiFetch(`/messages/conversations/${conv.id}/members/`, { method: "POST", ...ctx(), body: JSON.stringify({ username, ...extra }) }));
        } finally {
          await openConversation(conv);
        }
      },
    });
  }

  async function leave() {
    if (!selected) return;
    const ok = await askConfirm("Leave this group? You will lose access to it.", { title: "Leave group", confirmLabel: "Leave", destructive: true });
    if (!ok) return;
    try {
      await apiFetch(`/messages/conversations/${selected.id}/members/${encodeURIComponent(getUsername() || "")}/`, { method: "DELETE", ...ctx() });
      setSelected(null);
      setSelectedId(null);
      loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not leave");
    }
  }

  const loaded = conversations !== null;

  return (
    <div className="messages-page">
      <PageHeader
        title="Messages"
        intro="Family-wide, branch and household conversations are open to you. Other groups and one-to-one chats stay private unless their members grant you read-only access. Posting in a conversation adds you to it, openly."
        action={
          <div className="cluster">
            <NewButton onClick={newGroup}>New group</NewButton>
            <NewButton onClick={messageSomeone}>Message someone</NewButton>
          </div>
        }
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {done ? <Notice onDismiss={() => setDone(null)}>{done}</Notice> : null}

      <div className={selected ? "chat is-open" : "chat"}>
        <nav className="chat-list" aria-label="Conversations">
          <div className="filters chat-filters" role="group" aria-label="Filter conversations">
            <div className="filters-people">
              <PeopleField label="People" value={people} onChange={setPeople} />
            </div>
            <label className="ui-field inline">
              <span className="sr-only">Kind of conversation</span>
              <SearchSelect value={category} onChange={(event) => setCategory(event.target.value)} aria-label="Kind of conversation">
                <option value="">Any kind</option>
                <option value="family">Family-wide</option>
                <option value="branch">Family branch</option>
                <option value="household">Household</option>
                <option value="siblings">Siblings (with access)</option>
                <option value="project">Project (with access)</option>
                <option value="property">Property (with access)</option>
                <option value="event">Event (with access)</option>
                <option value="temporary">Temporary (with access)</option>
                <option value="custom">Custom group (with access)</option>
                <option value="direct">One-to-one (with access)</option>
              </SearchSelect>
            </label>
          </div>
          <form className="thread-search chat-search-results" role="search" onSubmit={(e) => {
            e.preventDefault();
            if (allQ.trim().length < 2) return setAllFound(null);
            apiFetch<{ conversation: { id: string; title: string }; message: Msg }[]>(`/messages/search/?q=${encodeURIComponent(allQ.trim())}`, ctx())
              .then(setAllFound).catch((err: Error) => setError(err.message));
          }}>
            <Search size={14} aria-hidden="true" />
            <input aria-label="Search every chat" value={allQ} onChange={(e) => setAllQ(e.target.value)} placeholder="Search every chat" />
            {allFound ? <button type="button" className="ui-icon-btn" aria-label="Clear search" onClick={() => { setAllQ(""); setAllFound(null); }}><X size={14} aria-hidden="true" /></button> : null}
          </form>
          {allFound ? (
            <ul aria-label="Messages found">
              {allFound.map((f) => (
                <li key={f.message.id}>
                  <button type="button" className="chat-row" onClick={() => openAt(f.conversation.id, f.message.id)}>
                    <span className="chat-row-main">
                      <span className="chat-row-top"><span className="chat-title">{f.conversation.title}</span><span className="chat-time">{formatRelative(f.message.created_at)}</span></span>
                      <span className="chat-row-bottom"><span className="chat-snippet">{f.message.author ? `${f.message.author}: ` : ""}{f.message.body}</span></span>
                    </span>
                  </button>
                </li>
              ))}
              {!allFound.length ? <li className="empty-line">Nothing found.</li> : null}
            </ul>
          ) : null}
          <button type="button" className="chat-saved-toggle" aria-expanded={savedOpen} onClick={() => setSavedOpen((v) => !v)}>
            <Bookmark size={14} aria-hidden="true" fill={savedOpen ? "currentColor" : "none"} /> Saved messages
          </button>
          {savedOpen ? (
            <SavedMessages refresh={messages} onOpen={openAt} onError={setError}
              onChanged={(id) => { if (selected?.id === id) void openConversation(selected); }} />
          ) : null}
          {!loaded ? <LoadState label="Loading conversations" /> : null}
          {loaded && conversations!.length === 0 ? <p className="empty-line">No conversations yet.</p> : null}
          <LocalPages rows={conversations || []} label="Conversation pages">{(page) => (
          <ul>
            {page.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  className="chat-row"
                  aria-current={selected?.id === c.id ? "true" : undefined}
                  onClick={() => openAt(c.id, null)}
                >
                  <span className={c.kind === "group" ? "chat-avatar group" : "chat-avatar"} aria-hidden="true">
                    {c.kind === "group" ? <Users size={16} /> : initials(c.title)}
                  </span>
                  <span className="chat-row-main">
                    <span className="chat-row-top">
                      <span className="chat-title">{c.title}</span>
                      {c.observer ? <span className="chat-badge">{c.public ? "Reading" : "Read-only access"}</span> : null}
                      {c.last_message ? <span className="chat-time">{formatRelative(c.last_message.at)}</span> : null}
                    </span>
                    <span className="chat-row-bottom">
                      <span className="chat-snippet">
                        {c.last_message ? `${c.last_message.author ? `${c.last_message.author}: ` : ""}${c.last_message.body}` : "No messages yet"}
                      </span>
                      {c.unread ? <span className="chat-unread num" aria-label={`${c.unread} unread`}>{c.unread}</span> : null}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
          )}</LocalPages>
        </nav>

        <section className="chat-thread" aria-label={selected ? `Conversation: ${selected.title}` : "Conversation"}>
          {!selected ? (
            <div className="chat-empty muted">
              {selectedId && loaded ? "That conversation is not in your list." : "Choose a conversation to read it."}
            </div>
          ) : (
            <Thread
              key={selected.id}
              conv={selected}
              members={members}
              messages={found ?? messages}
              searching={found !== null}
              replyTo={replyTo}
              setReplyTo={setReplyTo}
              onBack={() => setSelectedId(null)}
              onFound={setFound}
              onReload={() => { loadList(); void openConversation(selected); }}
              onError={setError}
              onAdd={addMember}
              onLeave={() => void leave()}
              onLive={mergeMessages}
              goTo={goTo}
              onArrived={() => setGoTo(null)}
              forwardTo={(conversations || []).filter((c) => c.id !== selected.id && !c.observer && c.status === "active")}
            />
          )}
        </section>
      </div>
      <ReportsPanel />
    </div>
  );
}

function Thread({
  conv, members, messages, searching, replyTo, setReplyTo, onBack, onFound, onReload, onError, onAdd, onLeave, onLive, forwardTo, goTo, onArrived,
}: {
  conv: Conversation; members: Member[]; messages: Msg[]; searching: boolean; replyTo: Msg | null; setReplyTo: (m: Msg | null) => void;
  onBack: () => void; onFound: (m: Msg[] | null) => void; onReload: () => void; onError: (e: string) => void; onAdd: () => void; onLeave: () => void;
  onLive: (m: Msg[]) => void; forwardTo: Conversation[];
  /** The message to go to, once it's here. */
  goTo: string | null; onArrived: () => void;
}) {
  const isAdmin = conv.my_role === "admin";
  const [typing, setTyping] = useState<string[]>([]);
  const [aiWriting, setAiWriting] = useState(false);
  const [view, setView] = useState("chat");
  const [asked, setAsked] = useState<string | null>(null);
  if (goTo !== asked) {
    setAsked(goTo);
    if (goTo) setView("chat");
  }
  const [scheduled, setScheduled] = useState(0);
  const [sent, setSent] = useState(0);
  const meName = getUsername();
  const since = useRef<string | null>(null);

  // Live while open (Part D2): new and changed messages and who is typing, every few seconds,
  // paused while the browser tab is hidden.
  useEffect(() => {
    let stop = false;
    let busy = false;
    const check = async () => {
      if (busy || document.visibilityState !== "visible") return;
      busy = true;
      try {
        const after = since.current ? `?after=${encodeURIComponent(new Date(new Date(since.current).getTime() - 2000).toISOString())}` : "";
        const live = await apiFetch<{ now: string; messages: Msg[]; typing: string[]; ai?: { writing: boolean } }>(`/messages/conversations/${conv.id}/live/${after}`, ctx());
        if (stop) return;
        since.current = live.now;
        setAiWriting(Boolean(live.ai?.writing));
        if (after) onLive(live.messages);
        setTyping((prev) => {
          const next = [...prev.filter((n) => live.typing.includes(n)), ...live.typing.filter((n) => !prev.includes(n))];
          return next.length === prev.length && next.every((n, i) => n === prev[i]) ? prev : next;
        });
      } catch {
        // A dropped connection waits for the next check.
      } finally {
        busy = false;
      }
    };
    void check();
    const t = window.setInterval(() => void check(), 3500);
    return () => {
      stop = true;
      window.clearInterval(t);
    };
  }, [conv.id, onLive]);

  function forward(m: Msg) {
    void askForm({
      title: "Forward to",
      submitLabel: "Forward",
      fields: [{ name: "to", label: "Chat", type: "select", required: true, options: forwardTo.map((c) => ({ value: c.id, label: c.title })) }],
      onSubmit: async (v) => {
        const r = await apiFetch<{ sent_to: string[]; not_sent?: string[]; documents_left_out: string[] }>(
          `/messages/conversations/${conv.id}/messages/${m.id}/`, { method: "POST", ...ctx(), body: JSON.stringify({ action: "forward", to: [text(v, "to")] }) });
        if (r.not_sent?.length) throw new Error("Not forwarded: someone in that chat can't open this file.");
        if (r.documents_left_out.length) onError("Forwarded without a file that someone there can't open.");
      },
    });
  }
  const { pinned, reloadPinned } = usePinned(conv.id);
  const admin = adminActions(conv.id, onReload, onError);
  const endRef = useRef<HTMLLIElement>(null);

  useEffect(() => {
    if (!searching) endRef.current?.scrollIntoView({ block: "end" });
  }, [messages.length, searching, view]);

  // After the line above, so going to a message wins over going to the newest.
  useEffect(() => {
    const at = goTo && view === "chat" ? document.getElementById(`msg-${goTo}`) : null;
    if (!at) return;
    at.scrollIntoView({ block: "center" });
    at.animate([{ backgroundColor: "color-mix(in srgb, var(--accent) 25%, transparent)" }, { backgroundColor: "transparent" }], 2400);
    onArrived();
  }, [goTo, messages, view, onArrived]);

  const changed = () => {
    onReload();
    void reloadPinned();
  };

  return (
    <>
      <header className="thread-head">
        <button type="button" className="ui-icon-btn thread-back" aria-label="Back to conversations" onClick={onBack}>
          <ArrowLeft size={18} aria-hidden="true" />
        </button>
        <div className="thread-title">
          <h2>{conv.title}</h2>
          <p className="muted small">
            {members.map((m) => memberLabel(m, conv)).join(", ")}
            {conv.posting_policy === "admins" ? " · Only administrators post" : ""}
          </p>
        </div>
        <ConversationSearch convId={conv.id} onFound={onFound} onError={onError} />
        <ActionMenu
          label="Conversation actions"
          actions={[
            { label: "Chat info", onSelect: () => setView("people") },
            { label: "Record an event", hidden: !conv.ai_available || Boolean(conv.observer) || conv.status !== "active", onSelect: () => {
              void apiFetch<{ notice?: string }>(`/messages/conversations/${conv.id}/ai/record/`, { method: "POST", ...ctx(), body: "{}" })
                .then((r) => { if (r.notice) onError(r.notice); else setAiWriting(true); }).catch((e) => onError(e instanceof Error ? e.message : "That didn't work."));
            } },
            { label: "Add someone", hidden: !(conv.kind === "group" && conv.can_add_members), onSelect: onAdd },
            { label: "Change name and description", hidden: !conv.can_edit_info, onSelect: () => editGroupInfo(conv, onReload) },
            { label: "Group settings", hidden: conv.kind !== "group" || Boolean(conv.observer), onSelect: () => setView("people") },
            { label: "Pause someone's posting", hidden: !isAdmin, onSelect: admin.pause },
            { label: "Leave group", hidden: conv.kind !== "group" || Boolean(conv.observer), destructive: true, onSelect: onLeave },
          ]}
        />
      </header>
      <div className="thread-tabs">
        <TabStrip kind="line" label="In this chat" value={view} onChange={setView} tabs={[
          { id: "chat", label: "Chat" },
          { id: "people", label: "People", count: members.length },
          { id: "files", label: "Photos and files" },
          ...(pinned.length ? [{ id: "pinned", label: "Pinned", count: pinned.length }] : []),
          ...(isAdmin ? [{ id: "scheduled", label: "Scheduled", count: scheduled }] : []),
        ]} />
      </div>
      {isAdmin ? <div className="thread-info" hidden={view !== "scheduled"}><ScheduledPosts convId={conv.id} refresh={sent} onError={onError} onCount={setScheduled} /></div> : null}
      {view === "people" ? (
        <div className="thread-info" aria-label="Chat info">
          {isAdmin && conv.kind === "group" ? (
            // Each member's controls, so a pause can be lifted and admins named.
            <ul className="plain-list" aria-label="Members">
              {members.map((m) => (
                <li key={m.username}>
                  <span className="small">{memberLabel(m, conv)}{m.can_post === false ? " · posting paused" : ""}</span>
                  {m.username !== meName ? (
                    <ActionMenu label={`Actions for ${m.name}`} actions={[
                      { label: "Make administrator", hidden: m.role === "admin", onSelect: () => admin.role(m.username, "admin") },
                      { label: "Remove as administrator", hidden: m.role !== "admin", onSelect: () => admin.role(m.username, "member") },
                      { label: "Let them post again", hidden: m.can_post !== false, onSelect: () => admin.restore(m.username) },
                      { label: "Pause their posting", hidden: m.can_post === false, onSelect: () => admin.pauseOne(m.username, m.name) },
                      { label: "Remove from the group", destructive: true, onSelect: () => admin.remove(m.username, m.name) },
                    ]} />
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <p className="small"><strong>Members:</strong> {members.map((m) => memberLabel(m, conv)).join(", ") || "None"}</p>
          )}
          {conv.kind === "group" && !conv.observer ? <GroupSettings group={conv} canChange={isAdmin} onChanged={onReload} onError={onError} /> : null}
          {conv.kind === "group" && conv.observer ? <p className="small"><strong>New members see earlier messages:</strong> {conv.history_visible_to_new_members ? "Yes" : "No"}</p> : null}
        </div>
      ) : null}
      {view === "files" ? <div className="thread-info"><RecordDocuments recordType="Conversation" recordId={conv.id} heading="Photos and files" /></div> : null}
      {view === "pinned" ? (
        <div className="thread-info">
          <ul className="plain-list" aria-label="Pinned messages">
            {pinned.map((p) => <li key={p.id}><span><strong>{p.author}</strong> <span className="muted small">{formatDateTime(p.created_at)}</span><span className="block">{p.body}</span></span></li>)}
          </ul>
        </div>
      ) : null}
      {view === "chat" ? (
        <>
          {pinned.length ? (
            <div className="thread-pinned">
              <Pin size={14} aria-hidden="true" />
              <span>{pinned.map((p) => `${p.author}: ${p.body.slice(0, 60)}`).join(" · ")}</span>
            </div>
          ) : null}
          {conv.observer ? (
            <p className="thread-note muted small">
              {conv.public
                ? "You're reading as the family affairs manager and aren't in this conversation. Posting adds you to it, and everyone in it sees that."
                : "Read-only access granted by its members. You can't post or change anything here."}
            </p>
          ) : null}
          {searching ? <p className="thread-note muted small">{messages.length} {messages.length === 1 ? "match" : "matches"}. Showing matches only.</p> : null}
          <ol className="thread-messages">
            {messages.map((m, i) => {
              // A label between days: Today, Yesterday, the weekday, or the date.
              const day = dayLabel(m.created_at);
              const divider = !searching && (i === 0 || dayLabel(messages[i - 1].created_at) !== day) ? <li className="day-divider">{day}</li> : null;
              return (
                <Fragment key={m.id}>
                  {divider}
                  {m.kind === "ai" ? (
                    <AiMessage m={m} convId={conv.id} askedByName={m.ai?.mine ? "you" : (members.find((x) => x.username === m.ai?.asked_by)?.name ?? "")}
                      onChanged={changed} onError={onError} />
                  ) : m.kind === "system" ? (
                    <li className="msg-system">{m.body}</li>
                  ) : (
                    <MessageItem m={m} base={`/conversations/${conv.id}/messages/`} isAdmin={isAdmin} onReply={setReplyTo} onChanged={changed} onError={onError}
                      onForward={conv.observer ? undefined : forward} canModerate={Boolean(conv.can_moderate)} />
                  )}
                </Fragment>
              );
            })}
            {!messages.length ? <li className="msg-system">{searching ? "Nothing matches." : "No messages yet. Say hello."}</li> : null}
            <li ref={endRef} className="thread-end" aria-hidden="true" />
          </ol>
          <TypingLine names={aiWriting ? [...typing, "FamilyAI"] : typing} />
          {conv.status === "active" ? (
            <Composer
              convId={conv.id}
              isAdmin={isAdmin}
              canPost={conv.can_post ?? true}
              members={members}
              canMentionEveryone={Boolean(conv.can_mention_everyone)}
              aiAvailable={Boolean(conv.ai_available)}
              replyTo={replyTo}
              clearReply={() => setReplyTo(null)}
              onSent={() => { setSent((n) => n + 1); onReload(); }}
              onError={onError}
            />
          ) : (
            <p className="muted composer-off">This conversation is {labelFor(conv.status).toLowerCase()}.</p>
          )}
        </>
      ) : null}
    </>
  );
}
