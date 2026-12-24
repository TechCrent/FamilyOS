import { useEffect, useRef, useState } from "react";
import { ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { router } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import * as DocumentPicker from "expo-document-picker";
import { Plus, SendHorizontal, X } from "lucide-react-native";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { IconButton, Meta, Title, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { sendToChat } from "@/lib/chatSend";
import { sizeText } from "@/lib/documents";
import { extensionLabel, fileIcon } from "@/lib/fileKinds";
import { markSent, takeOutgoing, type Outgoing, type Picked } from "@/lib/outbox";
import { useSession } from "@/lib/session";

const MAX_FILES = 10;

type Row = Picked & { caption: string };

/**
 * Sending files (see what's going first
 * (its kind, name and size), give each one a caption, add or take out files, then send. A photo sent
 * this way goes as it is, at full quality, like WhatsApp's "as document".
 */
export default function ComposeFiles() {
  const insets = useSafeAreaInsets();
  const { colors } = useTheme();
  const { call, session } = useSession();
  const toast = useToast();
  const [job] = useState<Outgoing | null>(() => takeOutgoing());
  const [rows, setRows] = useState<Row[]>(() => (job?.items || []).slice(0, MAX_FILES).map((p) => ({ ...p, caption: "" })));
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    if (!job) router.back();
  }, [job]);

  async function addMore() {
    const room = MAX_FILES - rows.length;
    if (room <= 0) return toast(`Up to ${MAX_FILES} files at a time.`);
    const r = await DocumentPicker.getDocumentAsync({ copyToCacheDirectory: true, multiple: true });
    if (r.canceled || !r.assets?.length) return;
    const more = r.assets.slice(0, room).map((a) => ({ uri: a.uri, name: a.name, type: a.mimeType || "application/octet-stream", size: a.size, caption: "" }));
    setRows((all) => [...all, ...more]);
  }

  // One stamp per preview, so the same file sent another day is a new message.
  const batch = useRef(String(Date.now()));

  async function send() {
    if (!job || busy || !rows.length) return;
    setBusy("Sending…");
    const sending = rows;
    const sentUris = new Set<string>();
    try {
      await sendToChat({
        call, session, conversationId: job.conversationId, kind: "file", replyToId: job.replyToId,
        items: sending.map((r) => ({ uri: r.uri, name: r.name, type: r.type, caption: r.caption, key: `${batch.current}|${r.uri}` })),
        onProgress: (done, total) => setBusy(total > 1 ? `Sending ${Math.min(done + 1, total)} of ${total}…` : "Sending…"),
        onItemSent: (i) => sentUris.add(sending[i].uri),
      });
      markSent(job.conversationId, job.replyToId);
      router.back();
    } catch (err) {
      setBusy(null);
      // What went stays sent and leaves the list; Send again sends only the rest.
      if (sentUris.size) {
        setRows((all) => all.filter((r) => !sentUris.has(r.uri)));
        markSent(job.conversationId, job.replyToId);
        toast(`${sentUris.size} sent. ${errorText(err, "The rest couldn't be sent")}`);
      } else {
        toast(errorText(err, "The files couldn't be sent"));
      }
    }
  }

  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1, backgroundColor: colors.bg }}>
      <View style={{ paddingTop: insets.top + 4, paddingHorizontal: 8, paddingBottom: 8, flexDirection: "row", alignItems: "center", gap: 4,
        borderBottomWidth: 1, borderBottomColor: colors.border, backgroundColor: colors.surface }}>
        <IconButton icon={X} label="Close without sending" onPress={() => router.back()} />
        <View style={{ flex: 1 }}>
          <Title size={20}>{rows.length === 1 ? "Send a file" : `Send ${rows.length} files`}</Title>
          <Meta>To: {job?.title}{job?.replyLabel ? ` · replying to ${job.replyLabel}` : ""}</Meta>
        </View>
      </View>

      <ScrollView contentContainerStyle={{ padding: 16, gap: 12 }} keyboardShouldPersistTaps="handled">
        {rows.map((r, i) => {
          const Icon = fileIcon(r.name, r.type);
          return (
            <View key={`${r.uri}-${i}`} style={{ borderRadius: 14, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface, overflow: "hidden" }}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: 12, padding: 14 }}>
                <View style={{ width: 46, height: 46, borderRadius: 12, alignItems: "center", justifyContent: "center", backgroundColor: colors["surface-2"] }}>
                  <Icon size={24} color={colors.text} />
                </View>
                <View style={{ flex: 1 }}>
                  <Text numberOfLines={2} style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 14 }}>{r.name}</Text>
                  <Meta>{[extensionLabel(r.name) || null, r.size ? sizeText(r.size) : null].filter(Boolean).join(" · ")}</Meta>
                </View>
                <IconButton icon={X} label={`Take out ${r.name}`} onPress={() => (rows.length === 1 ? router.back() : setRows((all) => all.filter((_, j) => j !== i)))} />
              </View>
              <TextInput value={r.caption} onChangeText={(t) => setRows((all) => all.map((x, j) => (j === i ? { ...x, caption: t } : x)))}
                placeholder="Add a caption…" placeholderTextColor={colors["text-muted"]} multiline accessibilityLabel={`Caption for ${r.name}`}
                style={{ borderTopWidth: 1, borderTopColor: colors.border, paddingHorizontal: 14, paddingVertical: 12, minHeight: 46,
                  color: colors.text, fontFamily: FONT.body, fontSize: 14 }} />
            </View>
          );
        })}
        {rows.length < MAX_FILES ? (
          <Pressable onPress={() => void addMore()} accessibilityRole="button"
            style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8, minHeight: 48, borderRadius: 14,
              borderWidth: 1, borderStyle: "dashed", borderColor: colors.border, backgroundColor: pressed ? colors["surface-2"] : "transparent" })}>
            <Plus size={18} color={colors.text} />
            <Text style={{ color: colors.text, fontFamily: FONT.strong }}>Add more files</Text>
          </Pressable>
        ) : null}
      </ScrollView>

      <View style={{ paddingHorizontal: 16, paddingTop: 10, paddingBottom: insets.bottom + 12, borderTopWidth: 1, borderTopColor: colors.border, backgroundColor: colors.surface }}>
        <Pressable onPress={() => void send()} disabled={Boolean(busy) || !rows.length} accessibilityRole="button"
          accessibilityLabel={`Send ${rows.length} file${rows.length === 1 ? "" : "s"} to ${job?.title || "the chat"}`}
          style={{ minHeight: 50, borderRadius: 25, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8, backgroundColor: colors.accent, opacity: busy ? 0.7 : 1 }}>
          {busy ? <ActivityIndicator color={colors["accent-text"]} /> : <SendHorizontal size={20} color={colors["accent-text"]} />}
          <Text style={{ color: colors["accent-text"], fontFamily: FONT.bold, fontSize: 15 }}>{busy || "Send"}</Text>
        </Pressable>
      </View>
    </KeyboardAvoidingView>
  );
}
