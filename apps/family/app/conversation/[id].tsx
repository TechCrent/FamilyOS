import { useCallback, useEffect, useRef, useState } from "react";
import { AccessibilityInfo, ActivityIndicator, AppState, Pressable, ScrollView, Text, View } from "react-native";
import { router, useFocusEffect, useLocalSearchParams } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import * as Clipboard from "expo-clipboard";
import * as DocumentPicker from "expo-document-picker";
import * as ImagePicker from "expo-image-picker";
import { ArrowDown, ArrowLeft, Bookmark, CalendarPlus, BookmarkX, Camera, Check, CheckCheck, Copy, CornerUpLeft, Download, Eye, FileImage, FileText, Forward, ImageIcon, Paperclip, Pencil, Pin, PinOff, Search, SendHorizontal, Share2, SmilePlus, Trash2, X } from "lucide-react-native";
import { noteTouch } from "@/lib/touchActivity";
import { ON_WEB } from "@/lib/onWeb";
import { appendFile } from "@/lib/formFile";
import { handOver, takeForward, takeSent, type Picked } from "@/lib/outbox";
import { ActionSheet, Empty, ErrorNote, greenText, GUTTER, IconButton, Meta, Row, Rows, Sheet, TextField, Title, useToast, type SheetAction } from "@/design/ui";
import { Linked } from "@/design/Linked";
import { MentionInput } from "@/design/MentionInput";
import { insertMention, mentionAt, mentionParts, suggest } from "@/lib/mentions";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { apiUpload, errorText, fileUrl } from "@/lib/api";
import { FilePreview, type PreviewFile } from "@/design/FilePreview";
import { ServerImage } from "@/design/ServerImage";
import { sizeText } from "@/lib/documents";
import { extensionLabel, fileIcon, withExtension } from "@/lib/fileKinds";
import { fetchDocument, openOrShare, saveToPhone } from "@/lib/fileSave";
import { formatDate, formatTime } from "@/lib/format";
import { useCamera, type CameraPhoto } from "@/lib/keptPhoto";
import { useMemberNames } from "@/lib/members";
import { shortWhen, type Conversation } from "@/lib/messaging";
import { useSession } from "@/lib/session";
import { useUnread } from "@/lib/unread";
import { MicButton, RecordingStrip, ReviewStrip, useRecorder, VoiceNotePlayer } from "@/design/VoiceNote";
import { TypingBubbles } from "@/design/TypingBubbles";
import { AiMessage, type AiInfo } from "@/design/ChatAI";
import { Appear, Tap } from "@/design/Motion";
import { ReasonSheet } from "@/design/forms";
import { useRecordNav } from "@/lib/navigation";
import { useDetailParams, useInPane } from "@/design/Split";
import { TourTarget } from "@/design/Tour";

/** Behind an @name in your own green bubble, so green still reads. */
const ON_BRAND = "#0B1F16";

type Reaction = { emoji: string; count: number; mine: boolean };
type Attachment = { id?: string; document_id: string | null; title: string | null; accessible: boolean; filename?: string; content_type?: string; size_bytes?: number; sent_as?: string | null };
type Message = {
  id: string;
  kind: string;
  author: string | null;
  body: string;
  created_at: string;
  status?: "sent" | "read";
  read_by?: string[];
  read_by_all?: boolean;
  retracted?: boolean;
  removed?: boolean;
  edited?: boolean;
  pinned?: boolean;
  bookmarked?: boolean;
  forwarded?: boolean;
  can_edit?: boolean;
  mentions?: string[];
  mentions_everyone?: boolean;
  reply_to?: { id: string; author: string | null; snippet: string; hidden: boolean } | null;
  reactions?: Reaction[];
  attachments?: Attachment[];
  /** FamilyAI's reply (kind "ai"): who called it, its cards and any event draft. */
  ai?: AiInfo;
};
type Detail = { id: string; title: string; kind: string; status: string; can_post?: boolean; can_mention_everyone?: boolean; unread?: number;
  observer?: boolean; last_read_at?: string | null; ai_available?: boolean };
type Member = { username: string; name: string; role: string };
type Live = { now: string; messages: Message[]; typing: string[]; ai?: { writing: boolean; notice: { id: string; text: string } | null }; reads?: { id: string; status: "sent" | "read"; read_by: string[]; read_by_all: boolean }[] };

const QUICK_REACTIONS = ["👍", "❤️", "😂", "🙏", "😮", "😢"];
const CHECK_EVERY_MS = 3000;
const FULL_RELOAD_MS = 30000;

/** "Today", "Yesterday", the weekday this week, else "2 Dec 2026". */
function dayLabel(iso: string, now = new Date()) {
  const d = new Date(iso);
  const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((start(now) - start(d)) / 86_400_000);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return d.toLocaleDateString("en-GB", { weekday: "long" });
  return formatDate(d);
}

function merge(current: Message[], incoming: Message[]) {
  if (!incoming.length) return current;
  const byId = new Map(current.map((m) => [m.id, m]));
  for (const m of incoming) byId.set(m.id, m);
  return [...byId.values()].sort((a, b) => a.created_at.localeCompare(b.created_at));
}

/** One conversation: messages oldest first, kept up to date while open, with the composer at the bottom. */
export default function ConversationScreen() {
  // `draft` comes from a message FamilyAI prepared: it is only filled in; the person presses Send.
  const { id, title: initialTitle, focus, draft: prepared } = useDetailParams<{ id: string; title?: string; focus?: string; draft?: string }>();
  useRecordNav("Conversation", id);  // into recently opened; pinning is in chat info
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { call, session } = useSession();
  const toast = useToast();
  const unread = useUnread();
  const { nameOf: familyName, me } = useMemberNames();
  const inPane = useInPane();
  const [detail, setDetail] = useState<Detail | null>(null);
  const [messages, setMessages] = useState<Message[] | null>(null);
  const [draft, setDraft] = useState(typeof prepared === "string" ? prepared.slice(0, 4000) : "");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<Message | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  // Names as this chat knows them, so Family Circle people (not in the family list) show by name.
  const nameOf = useCallback((username?: string | null) =>
    members.find((m) => m.username === username)?.name || familyName(username), [members, familyName]);
  const nameRef = useRef(nameOf);
  nameRef.current = nameOf;
  const [cursor, setCursor] = useState(0);
  const [pending, setPending] = useState<number | null>(null);
  const [typing, setTyping] = useState<string[]>([]);
  // FamilyAI is writing in this chat; and why a call of yours got no answer (only you are told).
  const [aiWriting, setAiWriting] = useState(false);
  const noticed = useRef("");
  const [replyTo, setReplyTo] = useState<Message | null>(null);
  const [editing, setEditing] = useState<Message | null>(null);
  const [menu, setMenu] = useState<Message | null>(null);
  const [reactFor, setReactFor] = useState<Message | null>(null);
  const [seenBy, setSeenBy] = useState<Message | null>(null);
  const [forwarding, setForwarding] = useState<Message | null>(null);
  const [chats, setChats] = useState<Conversation[]>([]);
  const [attaching, setAttaching] = useState(false);
  const [fileMenu, setFileMenu] = useState<Attachment | null>(null);
  const [seeing, setSeeing] = useState<PreviewFile | null>(null);
  // "Ask to see it" on a file you can't open (Batch 12.2): the attachment's id, never the document's.
  const [asking, setAsking] = useState<string | null>(null);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQ, setSearchQ] = useState("");
  const [searchRows, setSearchRows] = useState<Message[] | null>(null);
  const [pins, setPins] = useState<Message[]>([]);
  const [pinIndex, setPinIndex] = useState(0);
  const [newBelow, setNewBelow] = useState(false);
  const [firstUnread, setFirstUnread] = useState<string | null>(null);
  const scroller = useRef<ScrollView>(null);
  const messagesRef = useRef<Message[] | null>(null);
  const positions = useRef<Record<string, number>>({});
  // Only a message that arrives while the chat is open slides in.
  const openedAt = useRef(Date.now()).current;
  const since = useRef<string | null>(null);
  const atBottom = useRef(true);
  const lastTyping = useRef(0);
  const focused = useRef(false);
  const focusTries = useRef(0);
  // What was in the box before an edit started, put back when the edit ends (B10).
  const draftBeforeEdit = useRef("");
  const recorder = useRecorder({
    onError: (message) => toast(message),
    onRecorded: (uri, ms) => {
      const sec = Math.round(ms / 1000);
      void uploadAndSend({ uri, name: `Voice note ${Math.floor(sec / 60)}.${String(sec % 60).padStart(2, "0")}.m4a`, type: "audio/m4a" }, "voice_note");
    },
  });

  // The unread badge's refresh changes identity as counts change; held in a ref so marking read never
  // re-creates load() and sets off another reload.
  const refreshUnread = useRef(unread.refresh);
  refreshUnread.current = unread.refresh;
  const voice = recorder.live || Boolean(recorder.review);

  const markRead = useCallback(async () => {
    await call(`/messages/conversations/${id}/read/`, { method: "POST" }).catch(() => undefined);
    refreshUnread.current();
  }, [call, id]);

  const loadPins = useCallback(() => {
    call<Message[]>(`/messages/conversations/${id}/pinned/`).then(setPins).catch(() => setPins([]));
  }, [call, id]);

  const load = useCallback(async () => {
    try {
      const [info, list, people, live] = await Promise.all([
        call<Detail>(`/messages/conversations/${id}/`).catch(() => null),
        call<Message[]>(`/messages/conversations/${id}/messages/`),
        call<Member[]>(`/messages/conversations/${id}/members/`).catch(() => [] as Member[]),
        call<Live>(`/messages/conversations/${id}/live/`).catch(() => null),
      ]);
      if (info) setDetail(info);
      setMembers(people);
      // Where you stopped reading: the first of the unread messages from others, marked once on opening.
      setFirstUnread((prev) => {
        if (prev !== null || !info?.unread) return prev;
        const fromOthers = list.filter((m) => m.kind !== "system" && m.author !== me);
        const readTo = info.last_read_at ? new Date(info.last_read_at).getTime() : null;
        const first = readTo === null ? fromOthers[0] : fromOthers.find((m) => new Date(m.created_at).getTime() > readTo);
        // Unread, but older than this page: mark the top of what's loaded.
        return (first || fromOthers[0])?.id || null;
      });
      setMessages(list);
      if (live) since.current = live.now;
      setError(null);
      loadPins();
      await markRead();
    } catch (err) {
      setError(errorText(err));
    }
  }, [call, id, loadPins, markRead, me]);

  useEffect(() => {
    void load();
  }, [load]);

  // Live updates while the chat is open: new and changed messages, and typing.
  const polling = useRef(false);
  const poll = useCallback(async () => {
    if (!since.current || polling.current) return;
    polling.current = true;
    try {
      // Two seconds of overlap: a message saved just as the last check ran is still picked up; merge() drops repeats.
      const after = new Date(new Date(since.current).getTime() - 2000).toISOString();
      const live = await call<Live>(`/messages/conversations/${id}/live/?after=${encodeURIComponent(after)}`);
      since.current = live.now;
      setAiWriting(Boolean(live.ai?.writing));
      if (live.ai?.notice && live.ai.notice.id !== noticed.current) {
        noticed.current = live.ai.notice.id;
        toast(live.ai.notice.text);
      }
      // Kept in the order people started: newcomers go to the bottom, earlier typers move up.
      setTyping((prev) => {
        const next = [...prev.filter((n) => live.typing.includes(n)), ...live.typing.filter((n) => !prev.includes(n))];
        return next.length === prev.length && next.every((n, i) => n === prev[i]) ? prev : next;
      });
      // Ticks turn as soon as someone reads.
      if (live.reads?.length) {
        const reads = new Map(live.reads.map((r) => [r.id, r]));
        setMessages((cur) => {
          if (!cur) return cur;
          let changed = false;
          const next = cur.map((m) => {
            const r = reads.get(m.id);
            if (!r || (r.status === m.status && r.read_by_all === m.read_by_all && (r.read_by || []).length === (m.read_by || []).length)) return m;
            changed = true;
            return { ...m, status: r.status, read_by: r.read_by, read_by_all: r.read_by_all };
          });
          return changed ? next : cur;
        });
      }
      if (live.messages.length) {
        const fromOthers = live.messages.some((m) => m.author !== me && m.kind !== "system");
        setMessages((cur) => merge(cur || [], live.messages));
        if (fromOthers) {
          if (!atBottom.current) setNewBelow(true);
          void markRead();
          const last = [...live.messages].reverse().find((m) => m.author !== me && m.kind !== "system");
          if (last) AccessibilityInfo.announceForAccessibility(`New message from ${nameRef.current(last.author)}`);
        }
      }
    } catch {
      // A dropped connection just waits for the next check.
    } finally {
      polling.current = false;
    }
  }, [call, id, markRead, me]);

  // Checks run only while this chat is on screen and the app is in front (another screen on top pauses them).
  useFocusEffect(useCallback(() => {
    let active = AppState.currentState === "active";
    void poll();
    const tick = setInterval(() => active && void poll(), CHECK_EVERY_MS);
    const full = setInterval(() => active && void load(), FULL_RELOAD_MS);
    const sub = AppState.addEventListener("change", (s) => {
      active = s === "active";
      if (active) void poll();
    });
    return () => {
      clearInterval(tick);
      clearInterval(full);
      sub.remove();
    };
  }, [poll, load]));

  function scrollToMessage(messageId: string) {
    const y = positions.current[messageId];
    if (y === undefined) {
      toast("That message is further back than this chat has loaded.");
      return;
    }
    scroller.current?.scrollTo({ y: Math.max(0, y - 80), animated: true });
  }

  // Opened from a search result: go to that message once it's laid out.
  useEffect(() => {
    if (!focus || focused.current || !messages) return;
    const t = setTimeout(() => {
      if (positions.current[focus] !== undefined) {
        focused.current = true;
        scrollToMessage(focus);
      } else if (++focusTries.current >= 3) {
        focused.current = true;
        toast("That message is further back than this chat has loaded.");
      }
    }, 400);
    return () => clearTimeout(t);
  });

  function onDraftChange(t: string) {
    noteTouch(); // typing is use
    setDraft(t);
    setPending(null);
    const now = Date.now();
    if (t.trim() && now - lastTyping.current > 4000) {
      lastTyping.current = now;
      void call(`/messages/conversations/${id}/typing/`, { method: "POST" }).catch(() => undefined);
    }
  }

  async function postMessage(body: string, documentIds: string[], replyToId?: string) {
    const sent = await call<{ ai_call?: { writing?: boolean; notice?: string } }>(`/messages/conversations/${id}/messages/`, {
      method: "POST",
      // A per-send id so a retry after a dropped connection isn't stored twice.
      body: JSON.stringify({ body, client_id: `${Date.now()}-${Math.random().toString(36).slice(2)}`, reply_to: replyToId, document_ids: documentIds }),
    });
    if (sent?.ai_call?.writing) setAiWriting(true);
    if (sent?.ai_call?.notice) toast(sent.ai_call.notice);
  }

  async function recordEvent() {
    try {
      const out = await call<{ writing?: boolean; notice?: string }>(`/messages/conversations/${id}/ai/record/`, { method: "POST", body: "{}" });
      if (out.notice) toast(out.notice);
      else setAiWriting(true);
    } catch (err) {
      toast(errorText(err, "That didn't work. Try again."));
    }
  }

  async function send() {
    const body = draft.trim();
    if (!body || sending) return;
    setSending(true);
    setError(null);
    try {
      if (editing) {
        await call(`/messages/conversations/${id}/messages/${editing.id}/`, { method: "POST", body: JSON.stringify({ action: "edit", body }) });
        setEditing(null);
        setDraft(draftBeforeEdit.current);
        draftBeforeEdit.current = "";
      } else {
        await postMessage(body, [], replyTo?.id);
        setReplyTo(null);
        setDraft("");
      }
      setPending(null);
      lastTyping.current = 0; // the next keystroke says "typing" again straight away
      atBottom.current = true;
      await poll();
      await load();
    } catch (err) {
      setError(errorText(err, "Could not send"));
    } finally {
      setSending(false);
    }
  }

  async function act(m: Message, body: Record<string, unknown>, done?: string) {
    try {
      await call(`/messages/conversations/${id}/messages/${m.id}/`, { method: "POST", body: JSON.stringify(body) });
      if (done) toast(done);
      await load();
    } catch (err) {
      toast(errorText(err));
    }
  }

  // Photos and files: stored in Documents on this chat, then sent.
  // Photos and files open a preview first: edit, caption, then send.
  async function attach(source: "camera" | "photo" | "file" | "photo-as-file") {
    setAttaching(false);
    let picked: Picked[] = [];
    try {
      if (source === "camera") {
        const ok = await ImagePicker.requestCameraPermissionsAsync();
        if (!ok.granted) return toast("The camera isn't allowed. Allow it in the phone's settings.");
        const r = await openCamera({ mediaTypes: ["images"], quality: 1, exif: false });
        if (!r.canceled) picked = r.assets.map(taken);
      } else if (source === "photo") {
        const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 1, exif: false, allowsMultipleSelection: true, selectionLimit: 10 });
        if (!r.canceled) picked = r.assets.map((a) => ({ uri: a.uri, name: a.fileName || "Photo.jpg", type: a.mimeType || "image/jpeg", width: a.width, height: a.height }));
      } else {
        const r = await DocumentPicker.getDocumentAsync({ copyToCacheDirectory: true, multiple: true, type: source === "photo-as-file" ? ["image/*"] : "*/*" });
        if (!r.canceled) picked = r.assets.slice(0, 10).map((a) => ({ uri: a.uri, name: a.name, type: a.mimeType || "application/octet-stream", size: a.size }));
      }
    } catch {
      return toast("That couldn't be opened.");
    }
    if (!picked.length) return;
    handOver({ conversationId: id, title, items: picked, replyToId: replyTo?.id,
      replyLabel: replyTo ? (replyTo.author === me ? "yourself" : nameOf(replyTo.author)) : undefined });
    router.push(source === "camera" || source === "photo" ? "/compose/photos" : "/compose/files");
  }

  // Back from a preview or the photo viewer: drop the reply that went with what was sent; forward
  // a photo the viewer asked to forward.
  useFocusEffect(useCallback(() => {
    const sent = takeSent(id);
    if (sent) {
      setReplyTo((r) => (r && r.id === sent.replyToId ? null : r));
      atBottom.current = true;
    }
    const fwd = takeForward(id);
    if (fwd) {
      const m = (messagesRef.current || []).find((x) => x.id === fwd);
      if (m) void openForward(m);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]));

  async function uploadAndSend(picked: { uri: string; name: string; type: string }, kind: "photo" | "file" | "voice_note") {
    // The reply chosen when sending started; the text in the box stays as it is.
    const replyId = replyTo?.id;
    setSending(true);
    try {
      const form = new FormData();
      await appendFile(form, "file", picked);
      form.append("title", picked.name.replace(/\.[^.]+$/, ""));
      form.append("kind", kind);
      form.append("allow_duplicate", "true");
      const made = await apiUpload<{ document: { id: string } }>(`/documents/records/Conversation/${id}/`, form, session?.token, session?.familyGroupId);
      await postMessage("", [made.document.id], replyId);
      setReplyTo((r) => (r?.id === replyId ? null : r));
      atBottom.current = true;
      await poll();
      await load();
    } catch (err) {
      setError(errorText(err, "Couldn't send the file"));
    } finally {
      setSending(false);
    }
  }

  async function getFile(a: Attachment, how: "see" | "open" | "save") {
    setFileMenu(null);
    if (!a.document_id) return;
    try {
      const uri = await fetchDocument(a.document_id, a.filename || a.title || "file", session, a.content_type);
      if (how === "see") setSeeing({ uri, name: withExtension(a.filename || a.title || "file", a.content_type), mimeType: a.content_type, size: a.size_bytes });
      else if (how === "open") await openOrShare(uri, a.content_type, a.title || "File");
      else {
        const where = await saveToPhone(uri, a.filename || "file", a.content_type, a.title || undefined);
        if (where) toast(`Saved to ${where}`);
      }
    } catch (err) {
      toast(errorText(err));
    }
  }

  async function openForward(m: Message) {
    setForwarding(m);
    try {
      const rows = await call<Conversation[]>("/messages/conversations/");
      setChats(rows.filter((c) => c.id !== id && c.status === "active"));
    } catch {
      setChats([]);
    }
  }

  async function runSearch() {
    if (searchQ.trim().length < 2) return toast("Type two letters or more.");
    try {
      setSearchRows(await call<Message[]>(`/messages/conversations/${id}/search/?q=${encodeURIComponent(searchQ.trim())}`));
    } catch (err) {
      toast(errorText(err));
    }
  }

  // @mentions: who to suggest for the @word being typed.
  const at = mentionAt(draft, cursor);
  const candidates = [
    ...(detail?.can_mention_everyone ? [{ username: "all", name: "Everyone in this group", role: "" }] : []),
    ...members.filter((m) => m.username !== me),
    ...(detail?.ai_available && detail.can_post !== false ? [{ username: "ai", name: "FamilyAI", role: "" }] : []),
  ];
  const suggestions = at ? suggest(candidates, at.query) : [];
  function pick(username: string) {
    if (!at) return;
    const next = insertMention(draft, at, username);
    setDraft(next.text);
    setCursor(next.cursor);
    setPending(next.cursor);
  }

  const title = detail?.title || initialTitle || "Conversation";
  const taken = (a: CameraPhoto): Picked => ({ uri: a.uri, name: "Photo.jpg", type: a.mimeType || "image/jpeg", width: a.width, height: a.height });
  // A photo taken just before Android closed the app goes to its preview, as it would have.
  const openCamera = useCamera(`chat:${id}`, `the chat ${title}`, (photo) => {
    handOver({ conversationId: id, title, items: [taken(photo)] });
    router.push("/compose/photos");
  });
  const isGroup = detail?.kind === "group";
  messagesRef.current = messages;
  const canPost = detail ? detail.status === "active" && detail.can_post !== false : true;
  const subtitle = isGroup ? `${members.length} members · tap for info` : "Tap for info";

  function actionsFor(m: Message): SheetAction[] {
    const mine = Boolean(me && m.author === me);
    const gone = m.retracted || m.removed;
    if (gone) return [];
    const copy: SheetAction = { label: "Copy", icon: Copy, onPress: () => void Clipboard.setStringAsync(m.body).then(() => toast("Copied")) };
    // Someone reading a chat they aren't in (the console's observer view) can only read.
    if (detail?.observer) return m.body ? [copy] : [];
    const out: SheetAction[] = [
      { label: "Reply", icon: CornerUpLeft, onPress: () => startReply(m) },
      { label: "React", icon: SmilePlus, onPress: () => setReactFor(m) },
    ];
    if (m.body) out.push(copy);
    out.push({ label: "Forward", icon: Forward, onPress: () => void openForward(m) });
    out.push(m.bookmarked
      ? { label: "Remove from saved", icon: BookmarkX, onPress: () => void act(m, { action: "bookmark" }, "Removed from saved") }
      : { label: "Save", icon: Bookmark, hint: "Only you see your saved messages", onPress: () => void act(m, { action: "bookmark" }, "Saved") });
    out.push(m.pinned
      ? { label: "Unpin", icon: PinOff, onPress: () => void act(m, { action: "unpin" }, "Unpinned").then(loadPins) }
      : { label: "Pin", icon: Pin, hint: "Shown at the top of the chat", onPress: () => void act(m, { action: "pin" }, "Pinned").then(loadPins) });
    if (mine && isGroup) out.push({ label: "Seen by", icon: Eye, onPress: () => setSeenBy(m) });
    if (m.can_edit) out.push({ label: "Edit", icon: Pencil, onPress: () => startEdit(m) });
    // Asks first.
    if (mine) out.push({ label: "Delete for everyone", icon: Trash2, destructive: true, hint: "It shows that a message was deleted", onPress: () => setTimeout(() => setConfirmDelete(m), 320) });
    return out;
  }

  function startEdit(m: Message) {
    if (!editing) draftBeforeEdit.current = draft;
    setReplyTo(null);
    setEditing(m);
    setDraft(m.body);
  }

  function endEdit() {
    setEditing(null);
    setDraft(draftBeforeEdit.current);
    draftBeforeEdit.current = "";
  }

  function startReply(m: Message) {
    if (editing) endEdit();
    setReplyTo(m);
  }

  function tickText(m: Message) {
    const read = isGroup ? m.read_by_all : m.status === "read";
    return read ? (isGroup ? "Read by everyone" : "Read") : m.status === "read" ? "Read by some" : "Sent";
  }

  function ticks(m: Message) {
    // One tick: sent. Two green: read (a direct chat), or read by everyone (a group).
    const read = isGroup ? m.read_by_all : m.status === "read";
    const Icon = read ? CheckCheck : m.status === "read" ? CheckCheck : Check;
    return (
      <View accessible accessibilityLabel={tickText(m)}>
        <Icon size={15} color={read ? greenText(colors) : colors["text-muted"]} strokeWidth={2.25} />
      </View>
    );
  }

  /** What a screen reader says for a message: who, when, what, and for your own, whether it's been read. */
  function spoken(m: Message, mine: boolean, gone: boolean | undefined) {
    const what = gone
      ? m.retracted ? "This message was deleted" : "This message was removed"
      : [
          ...(m.attachments || []).map((a) =>
            !a.accessible ? "A document you can't open"
              : (a.content_type || "").startsWith("audio/") ? "Voice note"
              : (a.content_type || "").startsWith("image/") ? "Photo"
              : `File, ${a.title || "untitled"}`),
          m.body || null,
        ].filter(Boolean).join(". ");
    return [
      `${mine ? "You" : nameOf(m.author)}, ${formatTime(new Date(m.created_at))}`,
      m.forwarded && !gone ? "Forwarded" : null,
      what,
      m.edited ? "Edited" : null,
      m.pinned ? "Pinned" : null,
      mine && m.status && !gone ? tickText(m) : null,
    ].filter(Boolean).join(". ");
  }

  let lastDay = "";
  return (
    <View style={{ flex: 1, backgroundColor: colors.bg }}>
      <View style={{ paddingTop: insets.top + 4, paddingHorizontal: 8, paddingBottom: 8, flexDirection: "row", alignItems: "center", gap: 4, borderBottomWidth: 1, borderBottomColor: colors.border, backgroundColor: colors.surface }}>
        {inPane ? null : <IconButton icon={ArrowLeft} label="Back" onPress={() => (router.canGoBack() ? router.back() : router.replace("/messages"))} />}
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`${title}, chat info`}
          onPress={() => router.push({ pathname: "/conversation/info/[id]", params: { id } })}
          style={{ flex: 1, flexShrink: 1 }}
        >
          <Title size={20}>{title}</Title>
          <Meta>{subtitle}</Meta>
        </Pressable>
        {detail?.ai_available && canPost ? <IconButton icon={CalendarPlus} label="Record an event" onPress={() => void recordEvent()} /> : null}
        <IconButton icon={Search} label="Search this chat" onPress={() => setSearchOpen(true)} />
      </View>

      {pins.length ? (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`Pinned message ${pinIndex + 1} of ${pins.length}. Go to it.`}
          onPress={() => {
            const p = pins[pinIndex % pins.length];
            scrollToMessage(p.id);
            setPinIndex((i) => (i + 1) % pins.length);
          }}
          style={{ flexDirection: "row", alignItems: "center", gap: 8, paddingHorizontal: GUTTER, paddingVertical: 8, backgroundColor: colors["surface-2"], borderBottomWidth: 1, borderBottomColor: colors.border }}
        >
          <Pin size={16} color={colors.accent} />
          <Text numberOfLines={1} style={{ flex: 1, color: colors.text, fontFamily: FONT.body, fontSize: 13 }}>
            {pins[pinIndex % pins.length]?.body || "Pinned message"}
          </Text>
          {pins.length > 1 ? <Meta>{`${(pinIndex % pins.length) + 1}/${pins.length}`}</Meta> : null}
        </Pressable>
      ) : null}

      <View style={{ flex: 1 }}>
      <ScrollView
        ref={scroller}
        style={{ flex: 1 }}
        contentContainerStyle={{ paddingHorizontal: GUTTER, paddingVertical: 16, gap: 10, flexGrow: 1, justifyContent: "flex-end" }}
        onContentSizeChange={() => {
          if (atBottom.current) scroller.current?.scrollToEnd({ animated: false });
        }}
        // The message box or the keyboard took some of its room: keep the last message in sight.
        onLayout={() => {
          if (atBottom.current) scroller.current?.scrollToEnd({ animated: false });
        }}
        onScroll={({ nativeEvent: e }) => {
          atBottom.current = e.contentOffset.y + e.layoutMeasurement.height >= e.contentSize.height - 80;
          if (atBottom.current) setNewBelow(false);
        }}
        scrollEventThrottle={100}
        keyboardShouldPersistTaps="handled"
      >
        {messages === null && !error ? <ActivityIndicator color={colors.accent} /> : null}
        {messages && !messages.length ? <Meta style={{ textAlign: "center" }}>No messages yet. Say hello.</Meta> : null}
        {(messages || []).map((m) => {
          const day = dayLabel(m.created_at);
          const divider = day !== lastDay ? day : null;
          lastDay = day;
          const head = (
            <>
              {divider ? (
                <View style={{ alignSelf: "center", paddingHorizontal: 12, paddingVertical: 4, borderRadius: 12, backgroundColor: colors["surface-2"], marginVertical: 4 }}>
                  <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 12 }}>{divider}</Text>
                </View>
              ) : null}
              {m.id === firstUnread ? (
                <View accessibilityLabel="New messages from here" style={{ flexDirection: "row", alignItems: "center", gap: 8, marginVertical: 4 }}>
                  <View style={{ flex: 1, height: 1, backgroundColor: colors.accent }} />
                  <Text style={{ color: colors.accent, fontFamily: FONT.strong, fontSize: 12 }}>New messages</Text>
                  <View style={{ flex: 1, height: 1, backgroundColor: colors.accent }} />
                </View>
              ) : null}
            </>
          );
          if (m.kind === "ai") {
            return (
              <View key={m.id} onLayout={(e) => { positions.current[m.id] = e.nativeEvent.layout.y; }}>
                {head}
                <AiMessage body={m.body} ai={m.ai} chat={id} askedBy={m.ai?.mine ? "you" : nameOf(m.ai?.asked_by)} time={formatTime(new Date(m.created_at))}
                  onChange={() => void poll().then(() => load())} />
              </View>
            );
          }
          if (m.kind === "system") {
            return (
              <View key={m.id} onLayout={(e) => { positions.current[m.id] = e.nativeEvent.layout.y; }}>
                {head}
                <Meta style={{ textAlign: "center", fontStyle: "italic" }}>{m.body}</Meta>
              </View>
            );
          }
          const mine = Boolean(me && m.author === me);
          const gone = m.retracted || m.removed;
          return (
            <View key={m.id} onLayout={(e) => { positions.current[m.id] = e.nativeEvent.layout.y; }}>
              {head}
              <Appear index={new Date(m.created_at).getTime() > openedAt ? 0 : 99} style={{ alignSelf: mine ? "flex-end" : "flex-start", maxWidth: "84%" }}>
                {!mine && isGroup ? <Text style={{ color: colors["text-muted"], fontFamily: FONT.strong, fontSize: 12, marginBottom: 3, marginLeft: 4 }}>{nameOf(m.author)}</Text> : null}
                <Pressable
                  onLongPress={() => setMenu(m)}
                  delayLongPress={300}
                  accessibilityLabel={spoken(m, mine, gone)}
                  accessibilityHint="Press and hold for reply, react, forward and more"
                  accessibilityActions={gone || detail?.observer ? [{ name: "longpress", label: "More options" }] : [
                    { name: "reply", label: "Reply" },
                    { name: "react", label: "React" },
                    { name: "longpress", label: "More options" },
                  ]}
                  onAccessibilityAction={(e) => {
                    if (e.nativeEvent.actionName === "reply") startReply(m);
                    else if (e.nativeEvent.actionName === "react") setReactFor(m);
                    else setMenu(m);
                  }}
                  style={{
                    // A deleted message is drawn faint, its green much paler.
                    backgroundColor: gone ? (mine ? `${colors.accent}12` : `${colors.surface}99`) : mine ? colors.accent : colors.surface,
                    borderColor: gone ? (mine ? `${colors.accent}26` : `${colors.border}99`) : mine ? colors.accent : colors.bg === "#090909" ? colors.surface : colors.border,
                    borderWidth: 1,
                    borderRadius: 20,
                    borderBottomRightRadius: mine ? 6 : 20,
                    borderBottomLeftRadius: mine ? 20 : 6,
                    paddingHorizontal: 14,
                    paddingVertical: 10,
                    gap: 6,
                  }}
                >
                  {m.pinned && !gone ? (
                    <View pointerEvents="none" accessibilityElementsHidden importantForAccessibility="no-hide-descendants"
                      style={{ position: "absolute", top: -9, [mine ? "left" : "right"]: -7, width: 22, height: 22, borderRadius: 11, alignItems: "center", justifyContent: "center",
                        backgroundColor: colors.surface, borderWidth: 1, borderColor: `${colors.accent}66` }}>
                      <Pin size={12} color={colors.accent} style={{ transform: [{ rotate: "45deg" }] }} />
                    </View>
                  ) : null}
                  {m.forwarded && !gone ? <Text style={{ color: mine ? colors["accent-text"] : colors["text-muted"], fontFamily: FONT.body, fontSize: 12, fontStyle: "italic" }}>Forwarded</Text> : null}
                  {m.reply_to && !gone ? (
                    <Pressable onPress={() => scrollToMessage(m.reply_to!.id)} accessibilityRole="button" accessibilityLabel="Go to the message this replies to"
                      style={{ paddingHorizontal: 10, paddingVertical: 6, backgroundColor: colors["surface-2"], borderRadius: 12 }}>
                      <Text style={{ color: greenText(colors), fontFamily: FONT.strong, fontSize: 12 }}>{m.reply_to.author === me ? "You" : nameOf(m.reply_to.author)}</Text>
                      <Text numberOfLines={2} style={{ color: colors["text-secondary"], fontFamily: FONT.body, fontSize: 12 }}>{m.reply_to.hidden ? "A deleted message" : m.reply_to.snippet}</Text>
                    </Pressable>
                  ) : null}
                  {!gone ? (m.attachments || []).map((a, i) => {
                    if (!a.accessible || !a.document_id) return (
                      <Pressable key={i} accessibilityRole="button" accessibilityLabel="A document you can't open. Ask to see it."
                        disabled={!a.id} onPress={() => a.id && setAsking(a.id)} style={{ paddingVertical: 4, minHeight: 48, justifyContent: "center" }}>
                        <Meta style={mine ? { color: colors["accent-text"] } : undefined}>A document you can&apos;t open{a.id ? " · Ask to see it" : ""}</Meta>
                      </Pressable>
                    );
                    if ((a.content_type || "").startsWith("audio/")) {
                      return (
                        <View key={i} style={{ backgroundColor: colors["surface-2"], borderRadius: 14, paddingHorizontal: 8 }}>
                          <VoiceNotePlayer getUri={() => fileUrl(`/documents/${a.document_id}/download/`, session?.token, session?.familyGroupId)} label={a.title || "Voice note"} />
                        </View>
                      );
                    }
                    // A photo sent as a file shows as a file, as WhatsApp does with "as document".
                    if ((a.content_type || "").startsWith("image/") && a.sent_as !== "file") {
                      return (
                        <Pressable key={i} onPress={() => router.push({ pathname: "/viewer", params: { conversationId: id, messageId: m.id, documentId: a.document_id!, title: a.title || "Photo", filename: a.filename || "", contentType: a.content_type || "" } })}
                          onLongPress={() => setMenu(m)} accessibilityRole="button" accessibilityLabel={`Photo ${a.title || ""}. Open it full screen.`}>
                          <ServerImage path={`/documents/${a.document_id}/download/`} style={{ width: 220, height: 220, borderRadius: 10, backgroundColor: colors["surface-2"] }} resizeMode="cover" />
                        </Pressable>
                      );
                    }
                    const Icon = fileIcon(a.filename, a.content_type);
                    return (
                      <Pressable key={i} onPress={() => setFileMenu(a)} accessibilityRole="button" accessibilityLabel={`File ${a.title}. Save or open it.`}
                        style={{ flexDirection: "row", alignItems: "center", gap: 10, padding: 8, borderRadius: 10, backgroundColor: colors["surface-2"] }}>
                        <Icon size={22} color={colors.text} />
                        <View style={{ flexShrink: 1 }}>
                          <Text numberOfLines={1} style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 13 }}>{a.title}</Text>
                          <Meta>{[extensionLabel(a.filename) || null, a.size_bytes ? sizeText(a.size_bytes) : null].filter(Boolean).join(" · ")}</Meta>
                        </View>
                      </Pressable>
                    );
                  }) : null}
                  {m.body || gone ? (
                    <Text style={{ color: gone ? colors["text-muted"] : mine ? colors["accent-text"] : colors.text, opacity: gone ? 0.55 : 1, fontFamily: FONT.body, fontSize: 15, lineHeight: 21, fontStyle: gone ? "italic" : "normal" }}>
                      {gone
                        ? m.retracted ? "This message was deleted" : m.body
                        : mentionParts(m.body, m.mentions || [], Boolean(m.mentions_everyone), me).map((p, i) =>
                            p.kind === "plain" ? <Linked key={i} text={p.text} /> : (
                              <Text key={i} style={{ fontFamily: FONT.bold, ...(mine ? { color: colors.accent, backgroundColor: ON_BRAND } : { color: greenText(colors) }) }}>{mine ? `\u00a0${p.text}\u00a0` : p.text}</Text>
                            ),
                          )}
                    </Text>
                  ) : null}
                </Pressable>
                {(m.reactions || []).length && !gone ? (
                  <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 4, marginTop: 4, alignSelf: mine ? "flex-end" : "flex-start" }}>
                    {(m.reactions || []).map((r) => (
                      <Pressable key={r.emoji} onPress={() => void act(m, { action: "react", emoji: r.emoji })} accessibilityRole="button"
                        accessibilityLabel={`${r.emoji} ${r.count}${r.mine ? ", including you. Tap to take yours back." : ". Tap to add yours."}`}
                        style={{ flexDirection: "row", alignItems: "center", gap: 3, paddingHorizontal: 8, paddingVertical: 2, borderRadius: 12, borderWidth: 1,
                          borderColor: r.mine ? colors.accent : colors.border, backgroundColor: colors.surface }}>
                        <Text style={{ fontSize: 13 }}>{r.emoji}</Text>
                        <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 12 }}>{r.count}</Text>
                      </Pressable>
                    ))}
                  </View>
                ) : null}
                <View style={{ flexDirection: "row", alignItems: "center", gap: 4, marginTop: 3, alignSelf: mine ? "flex-end" : "flex-start", marginHorizontal: 4 }}>
                  <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 12 }}>
                    {[formatTime(new Date(m.created_at)), m.edited ? "Edited" : null, m.pinned ? "Pinned" : null].filter(Boolean).join(" · ")}
                  </Text>
                  {mine && m.status && !gone ? ticks(m) : null}
                </View>
              </Appear>
            </View>
          );
        })}
      </ScrollView>
      <TypingBubbles names={aiWriting ? [...typing, "FamilyAI"] : typing} showNames={isGroup || aiWriting} />
      </View>

      {newBelow ? (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="New messages. Go to the newest."
          onPress={() => { atBottom.current = true; setNewBelow(false); scroller.current?.scrollToEnd({ animated: true }); }}
          style={{ position: "absolute", alignSelf: "center", bottom: insets.bottom + 90, flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: 14, paddingVertical: 8, borderRadius: 20, backgroundColor: colors.accent }}
        >
          <Text style={{ color: colors["accent-text"], fontFamily: FONT.strong, fontSize: 13 }}>New messages</Text>
          <ArrowDown size={16} color={colors["accent-text"]} />
        </Pressable>
      ) : null}

      {error ? <View style={{ paddingHorizontal: GUTTER, paddingBottom: 8 }}><ErrorNote message={error} onRetry={() => void load()} /></View> : null}

      {canPost && suggestions.length ? (
        <View accessibilityLabel="People to mention" style={{ borderTopWidth: 1, borderTopColor: colors.border, backgroundColor: colors.surface, maxHeight: 240 }}>
          <ScrollView keyboardShouldPersistTaps="always">
            {suggestions.map((p) => (
              <Pressable
                key={p.username}
                accessibilityRole="button"
                accessibilityLabel={`Mention ${p.name}`}
                onPress={() => pick(p.username)}
                style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: 10, minHeight: 48, paddingHorizontal: GUTTER, backgroundColor: pressed ? colors["surface-2"] : "transparent" })}
              >
                <Text numberOfLines={1} style={{ flexShrink: 1, color: colors.text, fontFamily: FONT.strong, fontSize: 15 }}>{p.name}</Text>
                <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 13 }}>@{p.username}</Text>
              </Pressable>
            ))}
          </ScrollView>
        </View>
      ) : null}

      {canPost && (replyTo || editing) ? (
        <View style={{ flexDirection: "row", alignItems: "center", gap: 8, paddingHorizontal: GUTTER, paddingVertical: 8, borderTopWidth: 1, borderTopColor: colors.border, backgroundColor: colors["surface-2"] }}>
          <CornerUpLeft size={16} color={colors.accent} />
          <View style={{ flex: 1 }}>
            <Text style={{ color: colors.accent, fontFamily: FONT.strong, fontSize: 12 }}>
              {editing ? "Editing your message" : `Replying to ${replyTo!.author === me ? "yourself" : nameOf(replyTo!.author)}`}
            </Text>
            <Text numberOfLines={1} style={{ color: colors["text-secondary"], fontFamily: FONT.body, fontSize: 12 }}>{(editing || replyTo)!.body}</Text>
          </View>
          <IconButton icon={X} label="Cancel" onPress={() => { setReplyTo(null); if (editing) endEdit(); }} />
        </View>
      ) : null}

      {canPost ? (
        <View style={{ flexDirection: "row", alignItems: "flex-end", gap: 8, paddingHorizontal: 12, paddingTop: 10, paddingBottom: insets.bottom + 10, backgroundColor: colors.bg }}>
          {recorder.live ? <RecordingStrip elapsed={recorder.elapsed} levels={recorder.levels} locked={recorder.locked}
            onCancel={() => void recorder.stop(false)} onFinish={() => void recorder.finish()} /> : null}
          {recorder.review ? <ReviewStrip uri={recorder.review.uri} ms={recorder.review.ms} onCancel={() => void recorder.stop(false)} /> : null}
          {!editing && !voice ? <IconButton icon={Paperclip} label="Send a photo or file" onPress={() => setAttaching(true)} /> : null}
          {voice ? null : <TourTarget id="chat.box" style={{ flex: 1 }}><MentionInput
            names={[...members.map((x) => x.username), ...(detail?.ai_available ? ["ai"] : [])]}
            everyone={Boolean(detail?.can_mention_everyone)}
            green={greenText(colors)}
            accessibilityLabel="Message"
            value={draft}
            onChangeText={onDraftChange}
            onSelectionChange={({ nativeEvent }) => {
              setCursor(nativeEvent.selection.start);
              if (pending !== null && nativeEvent.selection.start === pending) setPending(null);
            }}
            selection={pending !== null && pending <= draft.length ? { start: pending, end: pending } : undefined}
            placeholder="Message"
            placeholderTextColor={colors["text-muted"]}
            selectionColor={colors.accent}
            multiline
            style={{ minHeight: 48, borderRadius: 24, borderWidth: 1, borderColor: colors.bg === "#090909" ? colors.surface : colors.border, backgroundColor: colors.surface, paddingHorizontal: 18, paddingTop: 13, paddingBottom: 13, fontSize: 15, fontFamily: FONT.body, color: colors.text }}
          /></TourTarget>}
          {voice || (!draft.trim() && !editing && !sending) ? (
            <TourTarget id="chat.mic"><MicButton live={recorder.live} locked={recorder.locked || Boolean(recorder.review)} onStart={() => void recorder.start()} onStop={() => void recorder.stop()} onCancel={() => void recorder.stop(false)} onLock={recorder.lock} /></TourTarget>
          ) : (
          <Tap
            accessibilityRole="button"
            accessibilityLabel={editing ? "Save the edit" : "Send"}
            accessibilityState={{ disabled: !draft.trim() || sending, busy: sending }}
            onPress={() => void send()}
            disabled={!draft.trim() || sending}
            to={0.88}
            style={{ width: 48, height: 48, borderRadius: 24, alignItems: "center", justifyContent: "center", backgroundColor: draft.trim() ? colors.accent : colors["surface-2"] }}
          >
            {sending ? <ActivityIndicator color={colors["accent-text"]} /> : editing ? <Check size={22} color={draft.trim() ? colors["accent-text"] : colors["text-muted"]} /> : <SendHorizontal size={22} color={draft.trim() ? colors["accent-text"] : colors["text-muted"]} strokeWidth={2} />}
          </Tap>
          )}
        </View>
      ) : (
        <View style={{ paddingHorizontal: GUTTER, paddingTop: 12, paddingBottom: insets.bottom + 12, borderTopWidth: 1, borderTopColor: colors.border, backgroundColor: colors.surface }}>
          <Meta>{detail?.status === "active" ? "Only some members can post here." : `This conversation is ${detail?.status || "closed"}.`}</Meta>
        </View>
      )}

      <ReasonSheet open={Boolean(asking)} title="Ask to see it" intro="Whoever looks after this document is asked to share it with you."
        prompt="Why do you need it? (optional)" submitLabel="Ask" required={false} onClose={() => setAsking(null)}
        onSubmit={async (reason) => {
          await call(`/messages/conversations/${id}/attachments/${asking}/ask/`, { method: "POST", body: JSON.stringify({ reason }) });
          setAsking(null);
          toast("Asked. You'll be told if it's shared.");
        }} />
      <ActionSheet open={Boolean(menu)} title={menu ? (menu.body || "Message").slice(0, 60) : ""} actions={menu ? actionsFor(menu) : []} onClose={() => setMenu(null)} />
      <ActionSheet
        open={Boolean(confirmDelete)}
        title="Delete for everyone?"
        actions={confirmDelete ? [{ label: "Delete for everyone", icon: Trash2, destructive: true, hint: "Everyone sees that a message was deleted.", onPress: () => { const m = confirmDelete; setConfirmDelete(null); void act(m, { action: "retract" }, "Deleted"); } }] : []}
        onClose={() => setConfirmDelete(null)}
      />
      <ActionSheet
        open={attaching}
        title="Send"
        onClose={() => setAttaching(false)}
        actions={[
          { label: "Take a photo", icon: Camera, onPress: () => void attach("camera") },
          { label: "Choose photos", icon: ImageIcon, hint: "Up to 10, with editing and captions", onPress: () => void attach("photo") },
          { label: "Choose files", icon: FileText, hint: "PDF, Word, Excel and more", onPress: () => void attach("file") },
          { label: "Send a photo as a file", icon: FileImage, hint: "Full quality, not made smaller", onPress: () => void attach("photo-as-file") },
        ]}
      />
      <ActionSheet
        open={Boolean(fileMenu)}
        title={fileMenu?.title || "File"}
        onClose={() => setFileMenu(null)}
        actions={fileMenu ? [
          { label: "Preview", icon: Eye, onPress: () => void getFile(fileMenu, "see") },
          { label: ON_WEB ? "Save" : "Save to phone", icon: Download, onPress: () => void getFile(fileMenu, "save") },
          { label: "Open or share", icon: Share2, onPress: () => void getFile(fileMenu, "open") },
        ] : []}
      />
      <Sheet open={Boolean(reactFor)} title="React" onClose={() => setReactFor(null)}>
        <View style={{ flexDirection: "row", justifyContent: "space-between", paddingVertical: 8 }}>
          {QUICK_REACTIONS.map((e) => (
            <Pressable key={e} accessibilityRole="button" accessibilityLabel={`React ${e}`} onPress={() => { const m = reactFor!; setReactFor(null); void act(m, { action: "react", emoji: e }); }}
              style={({ pressed }) => ({ width: 48, height: 48, borderRadius: 24, alignItems: "center", justifyContent: "center", backgroundColor: pressed ? colors["surface-2"] : "transparent" })}>
              <Text style={{ fontSize: 25 }}>{e}</Text>
            </Pressable>
          ))}
        </View>
      </Sheet>
      <Sheet open={Boolean(seenBy)} title="Seen by" onClose={() => setSeenBy(null)}>
        {seenBy?.read_by?.length ? (
          <Rows>{seenBy.read_by.map((u) => <Row key={u} icon={CheckCheck} title={nameOf(u)} strong={false} />)}</Rows>
        ) : <Meta>Nobody has read it yet.</Meta>}
      </Sheet>
      <Sheet open={Boolean(forwarding)} title="Forward to" onClose={() => setForwarding(null)}>
        {chats.length ? (
          <Rows>
            {chats.map((c) => (
              <Row key={c.id} title={c.title} strong={false} meta={c.kind === "group" ? "Group" : "Direct"} aside={shortWhen(c.last_message?.at) || null}
                onPress={async () => {
                  const m = forwarding!;
                  setForwarding(null);
                  try {
                    const r = await call<{ documents_left_out: string[]; not_sent?: string[] }>(`/messages/conversations/${id}/messages/${m.id}/`, { method: "POST", body: JSON.stringify({ action: "forward", to: [c.id] }) });
                    toast(r.not_sent?.length ? `Not forwarded: some in ${c.title} can't open this file` : r.documents_left_out?.length ?`Forwarded to ${c.title}, without a file some there can't open` : `Forwarded to ${c.title}`);
                  } catch (err) {
                    toast(errorText(err));
                  }
                }} />
            ))}
          </Rows>
        ) : <Empty>No other chats to forward to.</Empty>}
      </Sheet>
      <Sheet open={searchOpen} title="Search this chat" onClose={() => { setSearchOpen(false); setSearchRows(null); }}>
        <TextField label="Find" value={searchQ} onChangeText={setSearchQ} placeholder="A word or name" returnKeyType="search" onSubmitEditing={() => void runSearch()} autoFocus />
        {searchRows === null ? <Meta>Search, then tap a result to go to it.</Meta> : searchRows.length ? (
          <Rows>
            {searchRows.map((m) => (
              <Row key={m.id} title={m.body} strong={false} meta={`${m.author === me ? "You" : nameOf(m.author)} · ${shortWhen(m.created_at)}`}
                onPress={() => { setSearchOpen(false); setSearchRows(null); scrollToMessage(m.id); }} />
            ))}
          </Rows>
        ) : <Meta>Nothing in this chat says that.</Meta>}
      </Sheet>
      <FilePreview file={seeing} onClose={() => setSeeing(null)} />
    </View>
  );
}
