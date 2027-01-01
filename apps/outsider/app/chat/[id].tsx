import { useCallback, useEffect, useRef, useState } from "react";
import { ActivityIndicator, Image, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import * as DocumentPicker from "expo-document-picker";
import * as ImagePicker from "expo-image-picker";
import { router, useLocalSearchParams } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { ArrowLeft, Camera, CornerUpLeft, FileText, Image as ImageIcon, Pencil, Plus, SendHorizontal, Trash2, X } from "lucide-react-native";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { ActionSheet, ErrorNote, greenText, IconButton, Meta, PrimaryButton, Row, Rows, Sheet, Title, useToast } from "@/design/ui";
import { MicButton, RecordingStrip, ReviewStrip, useRecorder, VoiceNotePlayer } from "@/design/VoiceNote";
import { noteTouch } from "@/lib/touchActivity";
import { errorText, fileUrl } from "@/lib/api";
import { chatFilePath, fetchChatFile, shortHash, sizeText, uploadToChat, type ChatAttachment } from "@/lib/chatFiles";
import { useCamera, type CameraPhoto } from "@/lib/keptPhoto";
import { ChosenFile, FilePreview, type PreviewFile } from "@/design/FilePreview";
import { ServerImage } from "@/design/ServerImage";
import { Appear, Tap } from "@/design/Motion";
import { formatTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useDetailParams, useInPane } from "@/design/Split";
import { TourTarget } from "@/design/Tour";

type Reaction = { emoji: string; count: number; mine: boolean };
type ReplyTo = { id: string; author: string | null; snippet: string; hidden?: boolean };
type Message = {
  id: string; kind: string; author: string | null; body: string; created_at: string; retracted?: boolean; removed?: boolean; attachments?: ChatAttachment[];
  edited?: boolean; can_edit?: boolean; reply_to?: ReplyTo | null; reactions?: Reaction[];
};
type Live = { now: string; messages: Message[] };
/** A photo waiting in the preview, with its caption; `key` keeps its send id the same on a retry. */
type Outgoing = { uri: string; name: string; type: string; caption: string; key: string };

const QUICK_REACTIONS = ["👍", "❤️", "😂", "🙏", "😮", "😢"];

/** Messages by id, oldest first: what changed replaces what was there. */
function merge(list: Message[], incoming: Message[]): Message[] {
  const byId = new Map(list.map((m) => [m.id, m]));
  for (const m of incoming) byId.set(m.id, m);
  return [...byId.values()].sort((a, b) => (a.created_at < b.created_at ? -1 : a.created_at > b.created_at ? 1 : 0));
}

/** What kind of attachment it is, for drawing it and for screen readers. */
function kindOf(a: ChatAttachment): "voice" | "photo" | "file" {
  const type = a.content_type || "";
  if (a.sent_as === "voice_note" || type.startsWith("audio/")) return "voice";
  if (type.startsWith("image/") && a.sent_as !== "file") return "photo";
  return "file";
}

/** The words a screen reader hears for a message. */
function textOf(m: Message): string {
  if (m.body || m.retracted || m.removed || !m.attachments?.length) return m.body;
  const a = m.attachments[0];
  const kind = kindOf(a);
  return kind === "voice" ? "Voice note" : kind === "photo" ? "Photo" : `File${a.title ? `: ${a.title}` : ""}`;
}
type Chat = { id: string; title: string; kind: string; can_post: boolean };
type Member = { username: string; name: string };

const EVERY_MS = 4000;

/** A chat: text messages, newest at the bottom, checked for new ones every few seconds. */
export default function ChatScreen() {
  const { id } = useDetailParams<{ id: string }>();
  const inPane = useInPane();
  const { call, session } = useSession();
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const [chat, setChat] = useState<Chat | null>(null);
  const [names, setNames] = useState<Record<string, string>>({});
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attaching, setAttaching] = useState(false);
  const [viewing, setViewing] = useState<string | null>(null);
  // Reply, react, edit and delete, as in the family app.
  const [menuFor, setMenuFor] = useState<Message | null>(null);
  const [replyTo, setReplyTo] = useState<Message | null>(null);
  const [editing, setEditing] = useState<Message | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<Message | null>(null);
  const [preview, setPreview] = useState<Outgoing[]>([]);
  const [previewAt, setPreviewAt] = useState(0);
  const [files, setFiles] = useState<(PreviewFile & { key: string })[]>([]);
  const [fileError, setFileError] = useState<string | null>(null);
  const sendingFiles = useRef(false);
  const [seeing, setSeeing] = useState<PreviewFile | null>(null);
  const since = useRef<string | null>(null);
  const draftBeforeEdit = useRef("");
  const scroller = useRef<ScrollView>(null);
  // Only a message that arrives while the chat is open slides in.
  const openedAt = useRef(Date.now()).current;
  const toast = useToast();
  const recorder = useRecorder({
    onError: (message) => toast(message),
    onRecorded: (uri, ms) => {
      const sec = Math.round(ms / 1000);
      void sendFile({ uri, name: `Voice note ${Math.floor(sec / 60)}.${String(sec % 60).padStart(2, "0")}.m4a`, type: "audio/m4a" }, "voice_note");
    },
  });
  const voice = recorder.live || Boolean(recorder.review);

  const markRead = useCallback(() => {
    void call(`/messages/conversations/${id}/read/`, { method: "POST" }).catch(() => undefined);
  }, [call, id]);

  /** The whole chat, once on opening. The server's clock is read first, so nothing falls between. */
  const load = useCallback(async () => {
    try {
      const clock = await call<Live>(`/messages/conversations/${id}/live/`);
      const rows = await call<Message[]>(`/messages/conversations/${id}/messages/`);
      setMessages(rows);
      since.current = clock.now;
      markRead();
      setError(null);
    } catch (err) {
      setError(errorText(err));
    }
  }, [call, id, markRead]);

  /** Every few seconds: only what is new or changed since the last look. */
  const poll = useCallback(async () => {
    if (!since.current) return load();
    try {
      const live = await call<Live>(`/messages/conversations/${id}/live/?after=${encodeURIComponent(since.current)}`);
      since.current = live.now;
      if (live.messages.length) {
        setMessages((list) => merge(list, live.messages));
        markRead();
      }
      setError(null);
    } catch (err) {
      setError(errorText(err));
    }
  }, [call, id, load, markRead]);

  useEffect(() => {
    void call<Chat>(`/messages/conversations/${id}/`).then(setChat).catch((err) => setError(errorText(err)));
    void call<Member[] | { members: Member[] }>(`/messages/conversations/${id}/members/`).then((m) => {
      const list = Array.isArray(m) ? m : m.members || [];
      setNames(Object.fromEntries(list.map((x) => [x.username, x.name])));
    }).catch(() => undefined);
    since.current = null;
    void load();
    const timer = setInterval(() => void poll(), EVERY_MS);
    return () => clearInterval(timer);
  }, [call, id, load, poll]);

  async function send() {
    const body = draft.trim();
    if (!body || sending) return;
    setSending(true);
    try {
      if (editing) {
        await call(`/messages/conversations/${id}/messages/${editing.id}/`, { method: "POST", body: JSON.stringify({ action: "edit", body }) });
        setEditing(null);
        setDraft(draftBeforeEdit.current);
        draftBeforeEdit.current = "";
      } else {
        await call(`/messages/conversations/${id}/messages/`, { method: "POST", body: JSON.stringify({ body, reply_to: replyTo?.id, client_id: `${Date.now()}-${Math.random().toString(36).slice(2)}` }) });
        setDraft("");
        setReplyTo(null);
      }
      await poll();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSending(false);
    }
  }

  async function act(m: Message, body: Record<string, unknown>, done?: string) {
    try {
      await call(`/messages/conversations/${id}/messages/${m.id}/`, { method: "POST", body: JSON.stringify(body) });
      if (done) toast(done);
      await poll();
    } catch (err) {
      toast(errorText(err));
    }
  }

  function startEdit(m: Message) {
    draftBeforeEdit.current = draft;
    setReplyTo(null);
    setEditing(m);
    setDraft(m.body);
  }

  function stopEdit() {
    setEditing(null);
    setDraft(draftBeforeEdit.current);
    draftBeforeEdit.current = "";
  }

  /** The photos in the preview go one by one; each one sent leaves the preview, so Send again sends only the rest. */
  async function sendPreview() {
    if (sending || !preview.length) return;
    setSending(true);
    const replyId = replyTo?.id;
    let left = preview;
    try {
      for (let i = 0; i < preview.length; i++) {
        const it = preview[i];
        const docId = await uploadToChat(id, it, "photo", session);
        await call(`/messages/conversations/${id}/messages/`, { method: "POST", body: JSON.stringify({
          body: it.caption.trim(), document_ids: [docId], reply_to: i === 0 ? replyId : undefined, client_id: `photo-${shortHash(it.key)}`,
        }) });
        left = left.filter((x) => x.key !== it.key);
        if (i === 0) setReplyTo((r) => (r?.id === replyId ? null : r));
      }
      setPreview([]);
      await poll();
    } catch (err) {
      setPreview(left);
      setPreviewAt(0);
      toast(errorText(err, "The photo couldn't be sent"));
    } finally {
      setSending(false);
    }
  }

  function openPreview(assets: { uri: string; fileName?: string | null; mimeType?: string | null }[]) {
    const stamp = String(Date.now());
    setPreview(assets.slice(0, 10).map((a) => ({ uri: a.uri, name: a.fileName || "Photo.jpg", type: a.mimeType || "image/jpeg", caption: "", key: `${stamp}|${a.uri}` })));
    setPreviewAt(0);
  }

  /** Store the file on this chat, then send a message carrying it. The typed text stays in the box. */
  async function sendFile(picked: { uri: string; name: string; type: string }, kind: "photo" | "file" | "voice_note") {
    setSending(true);
    try {
      const docId = await uploadToChat(id, picked, kind, session);
      await call(`/messages/conversations/${id}/messages/`, { method: "POST", body: JSON.stringify({ body: "", document_ids: [docId], client_id: `${Date.now()}-${Math.random().toString(36).slice(2)}` }) });
      await poll();
    } catch (err) {
      setError(errorText(err, "Couldn't send it"));
    } finally {
      setSending(false);
    }
  }

  const fromCamera = (a: CameraPhoto) => ({ uri: a.uri, fileName: "Photo.jpg", mimeType: a.mimeType });
  // A photo taken just before Android closed the app goes to its preview, as it would have.
  const openCamera = useCamera(`chat:${id}`, chat?.title ? `the chat ${chat.title}` : "a chat", (photo) => openPreview([fromCamera(photo)]));

  /** The chosen files go one by one; each one sent leaves the list, so Send again sends only the rest. */
  async function sendFiles() {
    if (sendingFiles.current) return;
    sendingFiles.current = true;
    setSending(true);
    setFileError(null);
    try {
      for (const f of files) {
        const docId = await uploadToChat(id, { uri: f.uri, name: f.name, type: f.mimeType || "application/octet-stream" }, "file", session);
        // The same key when it is tried again, so a file that did go isn't posted twice.
        await call(`/messages/conversations/${id}/messages/`, { method: "POST", body: JSON.stringify({ body: "", document_ids: [docId], client_id: `file-${shortHash(f.key)}` }) });
        setFiles((all) => all.filter((x) => x.key !== f.key));
      }
      await poll();
    } catch (err) {
      setFileError(errorText(err, "Couldn't send it"));
    } finally {
      sendingFiles.current = false;
      setSending(false);
    }
  }

  async function seeFile(a: ChatAttachment) {
    try {
      const got = await fetchChatFile(id, a, session);
      setSeeing({ ...got, mimeType: a.content_type, size: a.size_bytes });
    } catch (err) {
      toast(errorText(err));
    }
  }

  async function attach(source: "camera" | "photo" | "file") {
    setAttaching(false);
    try {
      if (source === "camera") {
        const ok = await ImagePicker.requestCameraPermissionsAsync();
        if (!ok.granted) return toast("The camera isn't allowed. Allow it in the phone's settings.");
        const r = await openCamera({ mediaTypes: ["images"], quality: 0.8, exif: false });
        if (!r.canceled) openPreview(r.assets.map(fromCamera));
      } else if (source === "photo") {
        const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 0.8, exif: false, allowsMultipleSelection: true, selectionLimit: 10 });
        if (!r.canceled) openPreview(r.assets);
      } else {
        const r = await DocumentPicker.getDocumentAsync({ copyToCacheDirectory: true, multiple: true, type: "*/*" });
        if (!r.canceled) {
          const stamp = String(Date.now());
          setFileError(null);
          setFiles(r.assets.slice(0, 10).map((a) => ({ key: `${stamp}|${a.uri}`, uri: a.uri, name: a.name, mimeType: a.mimeType, size: a.size })));
        }
      }
    } catch {
      toast("That couldn't be opened.");
    }
  }

  function attachment(a: ChatAttachment, i: number) {
    if (!a.accessible || !a.document_id) return <Meta key={i}>Not available</Meta>;
    const path = chatFilePath(id, a.document_id);
    const kind = kindOf(a);
    if (kind === "voice") return <VoiceNotePlayer key={i} getUri={() => fileUrl(path, session?.token, session?.familyGroupId)} label={a.title || "Voice note"} />;
    if (kind === "photo") {
      return (
        <Pressable key={i} onPress={() => setViewing(path)} accessibilityRole="button" accessibilityLabel="Photo. Open it full screen.">
          <ServerImage path={path} style={{ width: 220, height: 220, borderRadius: 10, backgroundColor: colors["surface-2"] }} resizeMode="cover" />
        </Pressable>
      );
    }
    return (
      <Pressable key={i} onPress={() => void seeFile(a)} accessibilityRole="button"
        accessibilityLabel={`File ${a.title || ""}. Open it.`}
        style={{ flexDirection: "row", alignItems: "center", gap: 10, padding: 8, borderRadius: 10, backgroundColor: colors["surface-2"] }}>
        <FileText size={22} color={colors.text} />
        <View style={{ flexShrink: 1 }}>
          <Text numberOfLines={1} style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 13 }}>{a.title || a.filename || "File"}</Text>
          {a.size_bytes ? <Meta>{sizeText(a.size_bytes)}</Meta> : null}
        </View>
      </Pressable>
    );
  }

  const group = chat?.kind === "group";
  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={{ flex: 1, backgroundColor: colors.bg }}>
      <View style={{ paddingTop: insets.top + 4, paddingHorizontal: 8, flexDirection: "row", alignItems: "center", gap: 4, borderBottomWidth: 1, borderBottomColor: colors.border, paddingBottom: 8 }}>
        {inPane ? null : <IconButton icon={ArrowLeft} label="Back" onPress={() => (router.canGoBack() ? router.back() : router.replace("/messages"))} />}
        <Title size={20}>{chat?.title || ""}</Title>
      </View>
      {error ? <View style={{ padding: 12 }}><ErrorNote message={error} /></View> : null}
      <ScrollView ref={scroller} style={{ flex: 1 }} contentContainerStyle={{ padding: 16, gap: 8 }}
        onContentSizeChange={() => scroller.current?.scrollToEnd({ animated: false })}>
        {messages.map((m) => {
          if (m.kind !== "text") {
            return <Meta key={m.id} style={{ textAlign: "center", marginVertical: 4 }}>{m.body}</Meta>;
          }
          const mine = m.author === session?.username;
          const gone = m.retracted || m.removed;
          const reactions = (m.reactions || []).filter((x) => x.count > 0);
          return (
            <Appear key={m.id} index={new Date(m.created_at).getTime() > openedAt ? 0 : 99} style={{ alignSelf: mine ? "flex-end" : "flex-start", maxWidth: "82%" }}>
            <Pressable onLongPress={gone ? undefined : () => setMenuFor(m)} delayLongPress={350}
              style={{ backgroundColor: mine ? (gone ? `${colors.accent}33` : colors.accent) : colors.surface,
              borderRadius: 20, borderBottomRightRadius: mine ? 6 : 20, borderBottomLeftRadius: mine ? 20 : 6, paddingHorizontal: 14, paddingVertical: 9,
              borderWidth: 1, borderColor: mine ? "transparent" : colors.bg === "#090909" ? colors.surface : colors.border }}
              accessibilityLabel={`${mine ? "You" : names[m.author || ""] || m.author}, ${formatTime(m.created_at)}: ${textOf(m)}`}
              accessibilityHint={gone ? undefined : "Touch and hold to reply, react or more"}
              accessibilityActions={gone ? undefined : [{ name: "longpress", label: "Reply, react or more" }]}
              onAccessibilityAction={() => setMenuFor(m)}>
              {group && !mine ? <Text style={{ color: greenText(colors), fontFamily: FONT.strong, fontSize: 12, marginBottom: 2 }}>{names[m.author || ""] || m.author}</Text> : null}
              {m.reply_to && !gone ? (
                <View style={{ paddingHorizontal: 10, paddingVertical: 6, borderRadius: 12, backgroundColor: colors["surface-2"], marginBottom: 4 }}>
                  <Text style={{ color: greenText(colors), fontFamily: FONT.strong, fontSize: 12 }}>{m.reply_to.author === session?.username ? "You" : names[m.reply_to.author || ""] || m.reply_to.author || ""}</Text>
                  <Text numberOfLines={2} style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 12 }}>{m.reply_to.hidden ? "Message not available" : m.reply_to.snippet}</Text>
                </View>
              ) : null}
              {!m.retracted && !m.removed && m.attachments?.length ? <View style={{ gap: 6 }}>{m.attachments.map((a, i) => attachment(a, i))}</View> : null}
              {m.body || m.retracted || m.removed ? (
                <Text style={{ color: gone ? colors["text-muted"] : mine ? colors["accent-text"] : colors.text, fontFamily: FONT.body, fontSize: 15, lineHeight: 21, fontStyle: m.retracted || m.removed ? "italic" : "normal" }}>{m.body}</Text>
              ) : null}
              <Text style={{ color: mine && !gone ? colors["accent-text"] : colors["text-muted"], fontFamily: FONT.body, fontSize: 11, alignSelf: "flex-end", marginTop: 2 }}>{m.edited && !gone ? "Edited · " : ""}{formatTime(m.created_at)}</Text>
            </Pressable>
            {reactions.length && !gone ? (
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 4, marginTop: -4, alignSelf: mine ? "flex-end" : "flex-start", paddingHorizontal: 6 }}>
                {reactions.map((x) => (
                  <Pressable key={x.emoji} onPress={() => void act(m, { action: "react", emoji: x.emoji })} accessibilityRole="button"
                    accessibilityLabel={`${x.emoji} ${x.count}${x.mine ? ", yours. Take it back." : ". Add yours."}`}
                    style={{ flexDirection: "row", alignItems: "center", gap: 3, minHeight: 28, paddingHorizontal: 8, borderRadius: 14, borderWidth: 1,
                      borderColor: x.mine ? colors.accent : colors.border, backgroundColor: colors.surface }}>
                    <Text style={{ fontSize: 13 }}>{x.emoji}</Text>
                    {x.count > 1 ? <Text style={{ color: colors.text, fontFamily: FONT.body, fontSize: 12 }}>{x.count}</Text> : null}
                  </Pressable>
                ))}
              </View>
            ) : null}
            </Appear>
          );
        })}
      </ScrollView>
      {chat?.can_post !== false && (replyTo || editing) ? (
        <View style={{ flexDirection: "row", alignItems: "center", gap: 8, paddingHorizontal: 12, paddingVertical: 6, borderTopWidth: 1, borderTopColor: colors.border, backgroundColor: colors.surface }}>
          <View style={{ flex: 1, backgroundColor: colors["surface-2"], borderRadius: 12, paddingHorizontal: 10, paddingVertical: 6 }}>
            <Text style={{ color: colors.accent, fontFamily: FONT.strong, fontSize: 12 }}>
              {editing ? "Editing" : `Replying to ${replyTo?.author === session?.username ? "yourself" : names[replyTo?.author || ""] || replyTo?.author || ""}`}
            </Text>
            <Text numberOfLines={1} style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 12 }}>{(editing || replyTo) ? textOf((editing || replyTo) as Message) : ""}</Text>
          </View>
          <IconButton icon={X} label={editing ? "Stop editing" : "Stop replying"} onPress={() => (editing ? stopEdit() : setReplyTo(null))} />
        </View>
      ) : null}
      {!chat || chat.can_post === false ? null : (
        <View style={{ flexDirection: "row", alignItems: "flex-end", gap: 8, padding: 8, paddingBottom: insets.bottom + 8, backgroundColor: colors.bg }}>
          {recorder.live ? <RecordingStrip elapsed={recorder.elapsed} levels={recorder.levels} locked={recorder.locked}
            onCancel={() => void recorder.stop(false)} onFinish={() => void recorder.finish()} /> : null}
          {recorder.review ? <ReviewStrip uri={recorder.review.uri} ms={recorder.review.ms} onCancel={() => void recorder.stop(false)} /> : null}
          {voice || editing ? null : <IconButton icon={Plus} label="Send a photo or file" onPress={() => setAttaching(true)} />}
          {voice ? null : <TextInput value={draft} onChangeText={(t) => { noteTouch(); setDraft(t); }} placeholder="Message" placeholderTextColor={colors["text-muted"]} multiline
            accessibilityLabel="Message"
            style={{ flex: 1, minHeight: 44, maxHeight: 120, borderRadius: 22, paddingHorizontal: 16, paddingVertical: 10, backgroundColor: colors.surface, color: colors.text, fontFamily: FONT.body, fontSize: 15 }} />}
          {voice || (!draft.trim() && !sending && !editing) ? (
            <TourTarget id="chat.mic"><MicButton live={recorder.live} locked={recorder.locked || Boolean(recorder.review)} onStart={() => void recorder.start()} onStop={() => void recorder.stop()} onLock={recorder.lock}
              onCancel={() => void recorder.stop(false)} /></TourTarget>
          ) : (
            <Tap to={0.88} accessibilityRole="button" accessibilityLabel={editing ? "Save the change" : "Send"} onPress={() => void send()} disabled={sending || !draft.trim()}
              style={{ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: draft.trim() ? colors.accent : colors["surface-2"] }}>
              {sending ? <ActivityIndicator color="#111111" /> : <SendHorizontal size={20} color={draft.trim() ? "#111111" : colors["text-muted"]} />}
            </Tap>
          )}
        </View>
      )}
      <Sheet open={attaching} title="Send" onClose={() => setAttaching(false)}>
        <Rows>
          <Row icon={Camera} title="Camera" onPress={() => void attach("camera")} />
          <Row icon={ImageIcon} title="Photo" onPress={() => void attach("photo")} />
          <Row icon={FileText} title="File" onPress={() => void attach("file")} />
        </Rows>
      </Sheet>
      <Sheet open={Boolean(menuFor)} title="Message" onClose={() => setMenuFor(null)}>
        <View style={{ flexDirection: "row", justifyContent: "space-between", paddingVertical: 8 }}>
          {QUICK_REACTIONS.map((e) => (
            <Pressable key={e} accessibilityRole="button" accessibilityLabel={`React ${e}`}
              onPress={() => { const m = menuFor; setMenuFor(null); if (m) void act(m, { action: "react", emoji: e }); }}
              style={{ width: 48, height: 48, borderRadius: 24, alignItems: "center", justifyContent: "center", backgroundColor: colors["surface-2"] }}>
              <Text style={{ fontSize: 21 }}>{e}</Text>
            </Pressable>
          ))}
        </View>
        <Rows>
          {chat?.can_post === false ? null : <Row icon={CornerUpLeft} title="Reply" onPress={() => { const m = menuFor; setMenuFor(null); setEditing(null); setReplyTo(m); }} />}
          {menuFor && menuFor.author === session?.username && menuFor.can_edit && menuFor.body && chat?.can_post !== false ? (
            <Row icon={Pencil} title="Edit" onPress={() => { const m = menuFor; setMenuFor(null); if (m) startEdit(m); }} />
          ) : null}
          {menuFor && menuFor.author === session?.username ? (
            <Row icon={Trash2} title="Delete for everyone" onPress={() => { const m = menuFor; setMenuFor(null); setTimeout(() => setConfirmDelete(m), 320); }} />
          ) : null}
        </Rows>
      </Sheet>
      <ActionSheet open={Boolean(confirmDelete)} title="Delete this message for everyone?" onClose={() => setConfirmDelete(null)}
        actions={[{ label: "Delete for everyone", icon: Trash2, destructive: true, hint: "Everyone sees that a message was deleted.",
          onPress: () => { const m = confirmDelete; setConfirmDelete(null); if (m) void act(m, { action: "retract" }, "Deleted"); } }]} />
      <Modal visible={preview.length > 0} animationType="slide" onRequestClose={() => (sending ? undefined : setPreview([]))}>
        <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={{ flex: 1, backgroundColor: "#000000" }}>
          <View style={{ paddingTop: insets.top + 8, paddingHorizontal: 8, flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
            <Pressable onPress={() => setPreview([])} disabled={sending} accessibilityRole="button" accessibilityLabel="Don't send"
              style={{ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center" }}>
              <X size={24} color="#FFFFFF" />
            </Pressable>
            <Text style={{ color: "#FFFFFF", fontFamily: FONT.strong, fontSize: 15 }}>{preview.length > 1 ? `${Math.min(previewAt + 1, preview.length)} of ${preview.length}` : "Photo"}</Text>
            {preview.length > 1 ? (
              <Pressable onPress={() => { setPreview((all) => all.filter((_, j) => j !== previewAt)); setPreviewAt(0); }} disabled={sending} accessibilityRole="button" accessibilityLabel="Take this photo out"
                style={{ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center" }}>
                <Trash2 size={22} color="#FFFFFF" />
              </Pressable>
            ) : <View style={{ width: 44 }} />}
          </View>
          {preview[previewAt] ? <Image source={{ uri: preview[previewAt].uri }} style={{ flex: 1 }} resizeMode="contain" accessibilityLabel="The photo to send" /> : <View style={{ flex: 1 }} />}
          {preview.length > 1 ? (
            <ScrollView horizontal contentContainerStyle={{ gap: 6, padding: 8 }} style={{ flexGrow: 0 }}>
              {preview.map((p, i) => (
                <Pressable key={p.key} onPress={() => setPreviewAt(i)} accessibilityRole="button" accessibilityLabel={`Photo ${i + 1}`}
                  style={{ borderWidth: 2, borderColor: i === previewAt ? colors.accent : "transparent", borderRadius: 8 }}>
                  <Image source={{ uri: p.uri }} style={{ width: 52, height: 52, borderRadius: 6 }} />
                </Pressable>
              ))}
            </ScrollView>
          ) : null}
          <View style={{ flexDirection: "row", alignItems: "flex-end", gap: 8, padding: 8, paddingBottom: insets.bottom + 8 }}>
            <TextInput value={preview[previewAt]?.caption || ""} placeholder="Add a caption" placeholderTextColor="#BBBBBB" multiline accessibilityLabel="Caption"
              onChangeText={(t) => setPreview((all) => all.map((p, i) => (i === previewAt ? { ...p, caption: t } : p)))}
              style={{ flex: 1, minHeight: 44, maxHeight: 120, borderRadius: 22, paddingHorizontal: 16, paddingVertical: 10, backgroundColor: "#222222", color: "#FFFFFF", fontFamily: FONT.body, fontSize: 15 }} />
            <Pressable accessibilityRole="button" accessibilityLabel={preview.length > 1 ? `Send ${preview.length} photos` : "Send the photo"} onPress={() => void sendPreview()} disabled={sending}
              style={{ width: 48, height: 48, borderRadius: 24, alignItems: "center", justifyContent: "center", backgroundColor: colors.accent }}>
              {sending ? <ActivityIndicator color="#111111" /> : <SendHorizontal size={22} color="#111111" />}
            </Pressable>
          </View>
        </KeyboardAvoidingView>
      </Modal>
      <Sheet open={files.length > 0} title={files.length === 1 ? "Send a file" : `Send ${files.length} files`} onClose={() => (sending ? undefined : setFiles([]))}>
        <View style={{ gap: 14 }}>
          {files.map((f) => <ChosenFile key={f.key} file={f} onRemove={sending ? undefined : () => setFiles((all) => all.filter((x) => x.key !== f.key))} />)}
          {fileError ? <ErrorNote message={fileError} /> : null}
          <PrimaryButton label="Send" busy={sending} disabled={sending} onPress={() => void sendFiles()} />
        </View>
      </Sheet>
      <FilePreview file={seeing} onClose={() => setSeeing(null)} />
      <Modal visible={Boolean(viewing)} transparent animationType="fade" onRequestClose={() => setViewing(null)}>
        <View style={{ flex: 1, backgroundColor: "#000000", justifyContent: "center" }}>
          {viewing ? <ServerImage path={viewing} style={{ width: "100%", height: "80%" }} resizeMode="contain" accessibilityLabel="Photo" /> : null}
          <View style={{ position: "absolute", top: insets.top + 8, right: 8 }}>
            <Pressable onPress={() => setViewing(null)} accessibilityRole="button" accessibilityLabel="Close"
              style={{ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: "#00000080" }}>
              <X size={24} color="#FFFFFF" />
            </Pressable>
          </View>
        </View>
      </Modal>
    </KeyboardAvoidingView>
  );
}
