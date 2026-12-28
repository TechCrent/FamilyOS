"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { Bookmark, CornerUpLeft, Megaphone, Paperclip, Pin, Search, SmilePlus, X } from "lucide-react";
import { AttachmentView, OutgoingTray, VoiceRecorder, sendFiles, type Attachment, type Outgoing } from "./media";
import { apiFetch } from "@/lib/api";
import { askConfirm, askForm } from "@/components/ui/ask";
import { MentionTextArea } from "@/components/MentionTextArea";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { text } from "@/components/ui/FormDialog";
import { getFamilyGroupId, getToken, getUsername } from "@/lib/session";
import { DRAFT_EVENT, takeDraft } from "@/lib/draft";
import { insertMention, linkParts, mentionAt, mentionParts, suggest } from "@/lib/mentions";
import { formatDateTime, formatTime, labelFor, statusTone } from "@/lib/format";
import { Status } from "@/components/ui/Status";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { TimeInput } from "@/components/ui/TimeInput";

export type Msg = {
  id: string;
  kind: string;
  author: string | null;
  body: string;
  created_at: string;
  status?: "sent" | "read";
  read_by?: string[];
  retracted?: boolean;
  removed?: boolean;
  removed_reason?: string;
  edited?: boolean;
  /** Usernames the server recorded as @mentioned, and whether @everyone counted. */
  mentions?: string[];
  mentions_everyone?: boolean;
  reply_to?: { id: string; author: string | null; snippet: string; hidden: boolean } | null;
  reply_count?: number | null;
  reactions?: { emoji: string; count: number; mine: boolean }[];
  pinned?: boolean;
  bookmarked?: boolean;
  requires_ack?: boolean;
  acknowledged?: boolean | null;
  ack_count?: number | null;
  expired?: boolean;
  attachments?: Attachment[];
  forwarded?: boolean;
  poll?: { question: string; multiple: boolean; anonymous: boolean; closed: boolean; mine: number[]; note: string; results: { option: number; label: string; votes: number; voters?: string[] }[] } | null;
  can_edit?: boolean;
  /** FamilyAI's reply (kind "ai"): who called it, its cards. */
  ai?: import("./AiMessage").AiInfo;
};

/** The reactions the API stores, each with a name so the control is not a bare emoji. */
const REACTIONS: { emoji: string; name: string }[] = [
  { emoji: "👍", name: "Thumbs up" },
  { emoji: "❤️", name: "Heart" },
  { emoji: "😂", name: "Laughing" },
  { emoji: "😮", name: "Surprised" },
  { emoji: "🙏", name: "Thank you" },
  { emoji: "🎉", name: "Celebrate" },
];
const reactionName = (emoji: string) => REACTIONS.find((r) => r.emoji === emoji)?.name || "Reaction";

function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}

export function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/messages${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}

export function initials(name: string | null | undefined) {
  if (!name) return "?";
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] || "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase() || "?";
}

export function MessageItem({ m, base, isAdmin, onReply, onChanged, onError, onForward, canModerate = false }: {
  m: Msg; base: string; isAdmin: boolean; onReply: (m: Msg) => void; onChanged: () => void; onError: (e: string) => void;
  /** Forward this message to another chat. */
  onForward?: (m: Msg) => void;
  /** May remove other people's messages (a group admin or a family moderator; the server decides). */
  canModerate?: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(m.body);
  // Poll choices show at once; the server's answer replaces them on reload.
  const [myVotes, setMyVotes] = useState<number[] | null>(null);
  const hidden = m.retracted || m.removed;
  const announce = m.kind === "announce";

  async function act(body: Record<string, unknown>) {
    try {
      await call(`${base}${m.id}/`, "POST", body);
      onChanged();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  function report() {
    void askForm({
      title: "Report this message",
      intro: "It goes to the conversation's moderators. They see only this message.",
      submitLabel: "Report",
      fields: [{ name: "reason", label: "What's wrong with it?", type: "textarea", required: true }],
      onSubmit: (v) => call(`${base}${m.id}/`, "POST", { action: "report", reason: text(v, "reason") }).then(onChanged),
    });
  }

  function remove() {
    void askForm({
      title: "Remove this message",
      intro: "Everyone sees that a moderator removed it, and why. Its author is told.",
      submitLabel: "Remove",
      destructive: true,
      fields: [{ name: "reason", label: "Why (the author sees this)", type: "textarea", required: true }],
      onSubmit: (v) => call(`${base}${m.id}/`, "POST", { action: "remove", reason: text(v, "reason") }).then(onChanged),
    });
  }

  const totalVotes = m.poll ? m.poll.results.reduce((sum, r) => sum + r.votes, 0) : 0;

  return (
    <li id={`msg-${m.id}`} className={["msg", announce ? "announce" : "", hidden ? "hidden" : ""].filter(Boolean).join(" ")} aria-label={`Message from ${m.author ?? "system"}`}>
      <span className="msg-avatar" aria-hidden="true">{initials(m.author)}</span>
      <div className="msg-main">
        <div className="msg-head">
          <strong>{m.author}</strong>
          <time dateTime={m.created_at} title={formatDateTime(m.created_at)}>{formatTime(m.created_at)}</time>
          {m.edited ? <span className="muted">edited</span> : null}
          {m.pinned ? (
            <span className="msg-flag"><Pin size={12} aria-hidden="true" />Pinned</span>
          ) : null}
          {announce ? (
            <span className="msg-flag"><Megaphone size={12} aria-hidden="true" />Announcement{m.expired ? " (expired)" : ""}</span>
          ) : null}
        </div>
        {m.reply_to ? (
          <div className="msg-quote">
            <CornerUpLeft size={12} aria-hidden="true" />
            <span><strong>{m.reply_to.author}</strong> {m.reply_to.hidden ? <em>message no longer available</em> : m.reply_to.snippet}</span>
          </div>
        ) : null}
        {m.forwarded && !hidden ? <p className="msg-forwarded">Forwarded</p> : null}
        {editing ? (
          <form className="inline-add" onSubmit={(e) => { e.preventDefault(); void act({ action: "edit", body: draft }).then(() => setEditing(false)); }}>
            <input aria-label="Edit message" value={draft} onChange={(e) => setDraft(e.target.value)} />
            <Button type="submit" size="small">Save</Button>
            <Button type="button" size="small" variant="quiet" onClick={() => setEditing(false)}>Cancel</Button>
          </form>
        ) : (
          <p className="msg-body">
            {m.retracted || m.removed
              ? m.body
              : mentionParts(m.body, m.mentions || [], Boolean(m.mentions_everyone), getUsername()).map((p, i) =>
                  p.kind === "plain" ? linkParts(p.text).map((x, j) => x.url ? <a key={`${i}-${j}`} href={x.url} target="_blank" rel="noopener noreferrer">{x.text}</a> : x.text) : <strong key={i} className={p.kind === "me" ? "mention mention-me" : "mention"}>{p.text}</strong>,
                )}
            {m.removed && m.removed_reason ? ` (${m.removed_reason})` : ""}
          </p>
        )}
        {!hidden ? m.attachments?.map((a, i) => <AttachmentView key={i} a={a} onError={onError} />) : null}
        {m.poll ? (
          <fieldset className="poll" aria-label="Poll">
            <legend>{m.poll.question}</legend>
            {m.poll.results.map((r) => {
              const share = totalVotes ? Math.round((r.votes / totalVotes) * 100) : 0;
              return (
                <label key={r.option} className="poll-option">
                  <input
                    type={m.poll!.multiple ? "checkbox" : "radio"}
                    name={`poll-${m.id}`}
                    checked={(myVotes ?? m.poll!.mine).includes(r.option)}
                    disabled={m.poll!.closed}
                    onChange={(e) => {
                      const current = myVotes ?? m.poll!.mine;
                      const options = m.poll!.multiple ? (e.target.checked ? [...current, r.option] : current.filter((x) => x !== r.option)) : [r.option];
                      if (!options.length) return;
                      setMyVotes(options);
                      void act({ action: "vote", options });
                    }}
                  />
                  <span className="poll-label">{r.label}</span>
                  <span className="poll-count num">{r.votes}</span>
                  <span className="poll-bar" aria-hidden="true"><span style={{ width: `${share}%` }} /></span>
                  {r.voters && r.voters.length ? <span className="poll-voters muted small">{r.voters.join(", ")}</span> : null}
                </label>
              );
            })}
            <p className="muted small">{m.poll.note}{m.poll.closed ? " Closed." : ""}</p>
          </fieldset>
        ) : null}
        {m.requires_ack ? (
          <div className="msg-ack">
            {m.acknowledged ? (
              <Status tone="success">You acknowledged this</Status>
            ) : (
              <Button type="button" size="small" onClick={() => void act({ action: "acknowledge" })}>Acknowledge</Button>
            )}
            <span className="muted small">{m.ack_count} acknowledged. Acknowledging means you&apos;ve read it, not that you agree.</span>
          </div>
        ) : null}
        {m.reactions?.length ? (
          <div className="msg-reactions">
            {m.reactions.map((r) => (
              <button
                key={r.emoji}
                type="button"
                className={r.mine ? "reaction mine" : "reaction"}
                aria-pressed={r.mine}
                aria-label={`${reactionName(r.emoji)}, ${r.count}${r.mine ? ", including you" : ""}`}
                onClick={() => void act({ action: "react", emoji: r.emoji })}
              >
                <span aria-hidden="true">{r.emoji}</span> <span className="num">{r.count}</span>
              </button>
            ))}
          </div>
        ) : null}
        {m.status ? <p className="msg-receipt">{m.status === "read" ? `Read by ${m.read_by?.join(", ")}` : "Sent"}</p> : null}
      </div>
      {!hidden && m.kind !== "system" ? (
        <div className="msg-tools" role="toolbar" aria-label="Message actions">
          <ActionMenu
            label="Add a reaction"
            icon={<SmilePlus size={16} aria-hidden="true" />}
            actions={REACTIONS.map((r) => ({ label: `${r.emoji}  ${r.name}`, onSelect: () => void act({ action: "react", emoji: r.emoji }) }))}
          />
          <button type="button" className="ui-icon-btn" aria-label={m.reply_count ? `Reply (${m.reply_count} replies)` : "Reply"} title="Reply" onClick={() => onReply(m)}>
            <CornerUpLeft size={16} aria-hidden="true" />
          </button>
          <button type="button" className="ui-icon-btn" aria-pressed={Boolean(m.bookmarked)} aria-label={m.bookmarked ? "Remove from saved" : "Save"} title={m.bookmarked ? "Saved" : "Save"} onClick={() => void act({ action: "bookmark" })}>
            <Bookmark size={16} aria-hidden="true" fill={m.bookmarked ? "currentColor" : "none"} />
          </button>
          <ActionMenu
            actions={[
              { label: m.pinned ? "Unpin" : "Pin to the conversation", hidden: !isAdmin, onSelect: () => void act({ action: m.pinned ? "unpin" : "pin" }) },
              { label: "Forward", hidden: !onForward, onSelect: () => onForward?.(m) },
              { label: "Remove as moderator", destructive: true, hidden: !canModerate || Boolean(m.can_edit), onSelect: remove },
              { label: "Edit", hidden: !m.can_edit, onSelect: () => { setDraft(m.body); setEditing(true); } },
              { label: "Report", hidden: Boolean(m.can_edit), onSelect: report },
              {
                label: "Retract", destructive: true, hidden: !m.can_edit,
                onSelect: () => {
                  void askConfirm("Retract this message? Others will see that it was retracted.", { title: "Retract message", confirmLabel: "Retract", destructive: true })
                    .then((ok) => { if (ok) void act({ action: "retract" }); });
                },
              },
            ]}
          />
        </div>
      ) : null}
    </li>
  );
}

type Doc = { id: string; title: string };

export function Composer({ convId, isAdmin, canPost, members = [], canMentionEveryone = false, aiAvailable = false, replyTo, clearReply, onSent, onError }: {
  convId: string; isAdmin: boolean; canPost: boolean; members?: { username: string; name: string }[]; canMentionEveryone?: boolean;
  /** The conversation says FamilyAI can be asked here with @ai. */
  aiAvailable?: boolean;
  replyTo: Msg | null; clearReply: () => void; onSent: () => void; onError: (e: string) => void;
}) {
  const [draft, setDraft] = useState("");
  // @mentions: suggest the people in this conversation.
  const [cursor, setCursor] = useState(0);
  const area = useRef<HTMLTextAreaElement | null>(null);
  const me = getUsername();
  const at = mentionAt(draft, cursor);
  const suggestions = at
    ? suggest([
        ...(canMentionEveryone ? [{ username: "everyone", name: "Everyone in this group" }] : []),
        ...(aiAvailable ? [{ username: "ai", name: "FamilyAI" }] : []),
        ...members.filter((m) => m.username !== me),
      ], at.query)
    : [];
  function pick(username: string) {
    if (!at) return;
    const next = insertMention(draft, at, username);
    setDraft(next.text);
    setCursor(next.cursor);
    requestAnimationFrame(() => {
      area.current?.focus();
      area.current?.setSelectionRange(next.cursor, next.cursor);
    });
  }
  // A message FamilyAI prepared: put in the box for this person to send (ADR 0004: it never sends).
  useEffect(() => {
    let live = true;
    const take = () => void Promise.resolve().then(() => {
      const text = live ? takeDraft(convId) : "";
      if (text) {
        setDraft(text);
        area.current?.focus();
      }
    });
    take();
    window.addEventListener(DRAFT_EVENT, take);
    return () => { live = false; window.removeEventListener(DRAFT_EVENT, take); };
  }, [convId]);
  const [mode, setMode] = useState<"message" | "announcement" | "poll">("message");
  const [ack, setAck] = useState(false);
  const [publishAt, setPublishAt] = useState("");
  const [options, setOptions] = useState("");
  const [docs, setDocs] = useState<Doc[]>([]);
  const [docId, setDocId] = useState("");
  // Photos and files picked to send, each with its caption (Part D3).
  const [outgoing, setOutgoing] = useState<Outgoing[]>([]);
  const [sendingFiles, setSendingFiles] = useState(false);
  const picker = useRef<HTMLInputElement | null>(null);
  const lastTyping = useRef(0);

  useEffect(() => {
    apiFetch<{ id: string; title: string }[]>("/documents/", ctx()).then((d) => setDocs(d.map((x) => ({ id: x.id, title: x.title })))).catch(() => setDocs([]));
  }, []);

  if (!canPost) return <p className="muted composer-off">Only administrators post here, or your posting is paused.</p>;

  function clearOutgoing() {
    outgoing.forEach((o) => o.preview && URL.revokeObjectURL(o.preview));
    setOutgoing([]);
  }

  async function sendOutgoing() {
    setSendingFiles(true);
    try {
      await sendFiles(convId, outgoing, "photo", replyTo?.id);
      clearOutgoing();
      clearReply();
      onSent();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not send");
    } finally {
      setSendingFiles(false);
    }
  }

  function typing() {
    const now = Date.now();
    if (now - lastTyping.current < 4000) return;
    lastTyping.current = now;
    void call(`/conversations/${convId}/typing/`, "POST").catch(() => undefined);
  }

  async function send(e: FormEvent) {
    e.preventDefault();
    const body: Record<string, unknown> = { body: draft, client_id: crypto.randomUUID() };
    if (replyTo) body.reply_to = replyTo.id;
    if (docId) body.document_ids = [docId];
    if (mode === "announcement") {
      body.announcement = true;
      body.requires_ack = ack;
      if (publishAt) body.publish_at = new Date(publishAt).toISOString();
    }
    if (mode === "poll") body.poll = { question: draft, options: options.split(",").map((s) => s.trim()).filter(Boolean) };
    try {
      await call(`/conversations/${convId}/messages/`, "POST", body);
      setDraft("");
      setOptions("");
      setDocId("");
      setPublishAt("");
      clearReply();
      onSent();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not send");
    }
  }

  return (
    <form onSubmit={send} className="composer chat-composer">
      {replyTo ? (
        <div className="composer-reply">
          <CornerUpLeft size={14} aria-hidden="true" />
          <span>Replying to <strong>{replyTo.author}</strong>: {replyTo.body.slice(0, 80)}</span>
          <button type="button" className="ui-icon-btn" aria-label="Cancel reply" onClick={clearReply}><X size={14} aria-hidden="true" /></button>
        </div>
      ) : null}
      {outgoing.length ? (
        <OutgoingTray items={outgoing} onChange={setOutgoing} onCancel={clearOutgoing} onSend={() => void sendOutgoing()} busy={sendingFiles} />
      ) : null}
      <input ref={picker} type="file" multiple hidden aria-hidden="true"
        onChange={(e) => {
          const files = Array.from(e.target.files || []).slice(0, 10);
          setOutgoing((cur) => [...cur, ...files.map((file) => ({ file, caption: "", preview: file.type.startsWith("image/") ? URL.createObjectURL(file) : null }))].slice(0, 10));
          e.target.value = "";
        }} />
      <MentionTextArea
        aria-label={mode === "poll" ? "Poll question" : "Message"}
        areaRef={area}
        value={draft}
        usernames={[...members.map((m) => m.username), ...(aiAvailable ? ["ai"] : [])]}
        everyone={canMentionEveryone}
        onChange={(e) => { setDraft(e.target.value); setCursor(e.target.selectionStart ?? e.target.value.length); if (e.target.value.trim()) typing(); }}
        onSelect={(e) => setCursor(e.currentTarget.selectionStart ?? 0)}
        rows={2}
        placeholder={mode === "poll" ? "Ask a question" : "Write a message"}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && draft.trim()) {
            e.preventDefault();
            (e.currentTarget.form as HTMLFormElement | null)?.requestSubmit();
          }
        }}
      />
      {suggestions.length ? (
        <ul className="mention-list" role="listbox" aria-label="People to mention">
          {suggestions.map((p) => (
            <li key={p.username}>
              <button type="button" role="option" aria-selected="false" onMouseDown={(e) => e.preventDefault()} onClick={() => pick(p.username)}>
                <strong>{p.name}</strong> <span className="muted">@{p.username}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {mode === "poll" ? (
        <input className="composer-extra" aria-label="Poll options" value={options} onChange={(e) => setOptions(e.target.value)} placeholder="Options, comma-separated (2 to 10)" />
      ) : null}
      {mode === "announcement" ? (
        <div className="composer-extra cluster">
          <label className="check small"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> Ask everyone to acknowledge</label>
          <label className="check small">Publish at <TimeInput aria-label="Publish at" clockLabel="Publish at" type="datetime-local" value={publishAt} onChange={(e) => setPublishAt(e.target.value)} /></label>
        </div>
      ) : null}
      <div className="composer-bar">
        <div className="cluster">
          <SearchSelect aria-label="Type of post" value={mode} onChange={(e) => setMode(e.target.value as typeof mode)}>
            <option value="message">Message</option>
            {isAdmin ? <option value="announcement">Announcement</option> : null}
            <option value="poll">Poll</option>
          </SearchSelect>
          {mode === "message" ? (
            <>
              <button type="button" className="ui-icon-btn" aria-label="Send photos or files" title="Send photos or files" onClick={() => picker.current?.click()}>
                <Paperclip size={18} aria-hidden="true" />
              </button>
              <VoiceRecorder onError={onError} onSend={async (file) => {
                await sendFiles(convId, [{ file, caption: "", preview: null }], "voice_note", replyTo?.id);
                clearReply();
                onSent();
              }} />
            </>
          ) : null}
          {mode !== "poll" && docs.length ? (
            <SearchSelect aria-label="Attach one of your documents" value={docId} onChange={(e) => setDocId(e.target.value)}>
              <option value="">Attach a document</option>
              {docs.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}
            </SearchSelect>
          ) : null}
        </div>
        <Button type="submit" size="small" disabled={!draft.trim()}>{mode === "announcement" && publishAt ? "Schedule" : "Send"}</Button>
      </div>
    </form>
  );
}

/** Search within the open conversation. */
export function ConversationSearch({ convId, onFound, onError }: { convId: string; onFound: (m: Msg[] | null) => void; onError: (e: string) => void }) {
  const [q, setQ] = useState("");
  return (
    <form
      className="thread-search"
      role="search"
      onSubmit={(e) => {
        e.preventDefault();
        if (!q.trim()) return onFound(null);
        call<Msg[]>(`/conversations/${convId}/search/?q=${encodeURIComponent(q)}`).then(onFound).catch((err: Error) => onError(err.message));
      }}
    >
      <Search size={14} aria-hidden="true" />
      <input aria-label="Search this conversation" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search this conversation" />
      {q ? (
        <button type="button" className="ui-icon-btn" aria-label="Clear search" onClick={() => { setQ(""); onFound(null); }}>
          <X size={14} aria-hidden="true" />
        </button>
      ) : null}
    </form>
  );
}

export function usePinned(convId: string) {
  const [pinned, setPinned] = useState<Msg[]>([]);
  const load = useCallback(async () => {
    try {
      setPinned(await call<Msg[]>(`/conversations/${convId}/pinned/`));
    } catch {
      setPinned([]);
    }
  }, [convId]);
  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);
  return { pinned, reloadPinned: load };
}

/** Admin-only posting controls, as dialogs from the thread menu. */
export function adminActions(convId: string, onChanged: () => void, onError: (e: string) => void) {
  const policy = (body: Record<string, unknown>) => call(`/conversations/${convId}/policy/`, "POST", body);
  return {
    // The group's rule for people added later; members keep what they were given.
    history: (on: boolean) =>
      void call(`/conversations/${convId}/`, "PATCH", { history_visible_to_new_members: on }).then(onChanged).catch((err: Error) => onError(err.message)),
    announcementOnly: () => void policy({ posting_policy: "admins" }).then(onChanged).catch((err: Error) => onError(err.message)),
    everyone: () => void policy({ posting_policy: "everyone" }).then(onChanged).catch((err: Error) => onError(err.message)),
    pause: () =>
      void askForm({
        title: "Pause someone's posting",
        intro: "They can still read. They'll see your reason.",
        submitLabel: "Pause posting",
        fields: [
          { name: "username", label: "Person", type: "person", valueKey: "username", required: true },
          { name: "reason", label: "Why", type: "textarea", required: true },
        ],
        onSubmit: (v) => policy({ username: text(v, "username"), allowed: false, reason: text(v, "reason") }).then(onChanged),
      }),
    // One person at a time, from the member list.
    pauseOne: (username: string, name: string) =>
      void askForm({
        title: `Pause ${name}'s posting`, intro: "They can still read. They'll see your reason.", submitLabel: "Pause posting",
        fields: [{ name: "reason", label: "Why", type: "textarea", required: true }],
        onSubmit: (v) => policy({ username, allowed: false, reason: text(v, "reason") }).then(onChanged),
      }),
    restore: (username: string) => void policy({ username, allowed: true, reason: "" }).then(onChanged).catch((err: Error) => onError(err.message)),
    role: (username: string, role: "admin" | "member") =>
      void call(`/conversations/${convId}/members/${username}/`, "PATCH", { role }).then(onChanged).catch((err: Error) => onError(err.message)),
    remove: (username: string, name: string) =>
      void askConfirm(`${name} stops seeing new messages. What they wrote stays.`, { title: `Remove ${name} from the group?`, confirmLabel: "Remove", destructive: true }).then((ok) => {
        if (ok) void call(`/conversations/${convId}/members/${username}/`, "DELETE").then(onChanged).catch((err: Error) => onError(err.message));
      }),
  };
}

type Scheduled = { id: string; body: string; publish_at: string; requires_ack: boolean; status: string };

/** Announcements waiting to go out, for the admins who can cancel them. */
export function ScheduledPosts({ convId, refresh, onError, onCount }: { convId: string; refresh: number; onError: (e: string) => void; onCount: (n: number) => void }) {
  const [items, setItems] = useState<Scheduled[]>([]);
  const load = useCallback(() => {
    call<Scheduled[]>(`/conversations/${convId}/scheduled/`).then(setItems).catch(() => setItems([]));
  }, [convId]);
  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load, refresh]);
  const waiting = items.length;
  useEffect(() => onCount(waiting), [onCount, waiting]);
  if (!waiting) return <p className="empty-line">Nothing scheduled.</p>;
  return (
    <div aria-label="Scheduled announcements">
      <ul className="plain-list">
        {items.map((s) => (
          <li key={s.id}>
            <span className="small">{formatDateTime(s.publish_at)} · {s.body.slice(0, 80)}</span>
            <Button type="button" size="small" variant="quiet" onClick={() => void askConfirm("It won't be sent.", { title: "Cancel this announcement?", confirmLabel: "Cancel it", destructive: true }).then((ok) => {
              if (ok) void call(`/conversations/${convId}/scheduled/?id=${s.id}`, "DELETE").then(load).catch((err: Error) => onError(err.message));
            })}>Cancel</Button>
          </li>
        ))}
      </ul>
    </div>
  );
}

type Report = { id: string; conversation: string; status: string; reason: string; reported_by: string; message_author: string; text: string; decision: string;
  attachments?: Attachment[] };

export function ReportsPanel() {
  const [reports, setReports] = useState<Report[]>([]);
  const load = useCallback(async () => {
    try {
      setReports(await call<Report[]>("/reports/"));
    } catch {
      setReports([]);
    }
  }, []);
  useEffect(() => {
    if (getToken()) void Promise.resolve().then(load);
  }, [load]);
  if (!reports.length) return null;

  function decide(r: Report, remove: boolean) {
    void askForm({
      title: remove ? "Remove the message" : "Take no action",
      intro: `“${r.text}”`,
      submitLabel: remove ? "Remove message" : "Record decision",
      destructive: remove,
      fields: [{ name: "decision", label: remove ? "Reason for removing it (the author sees this)" : "Why no action?", type: "textarea", required: true }],
      onSubmit: (v) => call(`/reports/${r.id}/`, "POST", { remove, decision: text(v, "decision") }).then(load),
    });
  }

  return (
    <section className="section-card reports" aria-label="Reported messages">
      <div className="section-head">
        <h2>Reported messages</h2>
      </div>
      <p className="muted small section-lead">You see only the reported text, not the rest of the conversation. Every decision is recorded and both people are told.</p>
      <ul className="plain-list">
        {reports.map((r) => (
          <li key={r.id} className="report-row">
            <div>
              <p className="report-text">“{r.text}”</p>
              {(r.attachments || []).map((a, i) => <AttachmentView key={i} a={a} />)}
              <p className="muted small">
                {r.message_author} in {r.conversation} · reported by {r.reported_by}: {r.reason}
                {r.decision ? ` · ${r.decision}` : ""}
              </p>
            </div>
            <div className="cluster">
              <Status tone={statusTone(r.status)}>{labelFor(r.status)}</Status>
              {r.status === "open" ? (
                <>
                  <Button type="button" size="small" variant="secondary" onClick={() => decide(r, false)}>No action</Button>
                  <Button type="button" size="small" variant="destructive" onClick={() => decide(r, true)}>Remove</Button>
                </>
              ) : null}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
