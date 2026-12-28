import { useCallback, useRef, useState } from "react";
import { ActivityIndicator, Image, Modal, ScrollView, Text, TextInput, View, useWindowDimensions } from "react-native";
import * as ImagePicker from "expo-image-picker";
import { manipulateAsync, SaveFormat } from "expo-image-manipulator";
import { Check, ImagePlus, Trash2, X } from "lucide-react-native";
import { Appear, Pop, Tap } from "@/design/Motion";
import { ServerImage } from "@/design/ServerImage";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { Body, IconButton, Meta, PrimaryButton, SecondaryButton, Sheet, useToast } from "@/design/ui";
import { apiUpload, errorText } from "@/lib/api";
import { appendFile } from "@/lib/formFile";
import { photoPath, photosPath, queueLine, roomLeft, shrinkTo, toSend, type QueuedPhoto, type RecordKind, type RecordPhoto } from "@/lib/recordPhotos";
import { useSession } from "@/lib/session";

const THUMB = 112;

/**
 * Photos waiting to go onto a story or an archive item. They are picked here (and turned into ordinary JPEGs of a
 * sensible size, whatever the phone gave: HEIC included), then sent one by one, in order, once the record exists.
 * A photo that fails stays in the list with its caption, so "try again" sends only what is left.
 */
export function usePhotoQueue() {
  const { session } = useSession();
  const toast = useToast();
  const [queue, setQueue] = useState<QueuedPhoto[]>([]);
  const [sending, setSending] = useState(false);
  const latest = useRef(queue);
  latest.current = queue;

  const patch = useCallback((key: string, change: Partial<QueuedPhoto>) => setQueue((q) => q.map((p) => (p.key === key ? { ...p, ...change } : p))), []);

  const choose = useCallback(async (room: number) => {
    if (room < 1) return;
    const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 1, exif: false, allowsMultipleSelection: true, selectionLimit: room });
    if (r.canceled || !r.assets?.length) return;
    const added: QueuedPhoto[] = [];
    for (const a of r.assets.slice(0, room)) {
      try {
        const step = shrinkTo(a.width, a.height);
        const out = await manipulateAsync(a.uri, step ? [{ resize: step }] : [], { compress: 0.85, format: SaveFormat.JPEG });
        added.push({ key: `${Date.now()}-${added.length}-${Math.random().toString(36).slice(2)}`, uri: out.uri, caption: "", state: "waiting" });
      } catch {
        toast("One photo couldn't be used.");
      }
    }
    setQueue((q) => [...q, ...added]);
  }, [toast]);

  const remove = useCallback((key: string) => setQueue((q) => q.filter((p) => p.key !== key)), []);
  const reset = useCallback(() => setQueue([]), []);
  const caption = useCallback((key: string, text: string) => patch(key, { caption: text }), [patch]);

  /** Sends what is left, in order, to a record that exists. Stops at the first that fails so the order stays right. */
  const send = useCallback(async (kind: RecordKind, recordId: string): Promise<boolean> => {
    setSending(true);
    try {
      for (const p of toSend(latest.current)) {
        patch(p.key, { state: "sending", problem: undefined });
        try {
          const form = new FormData();
          await appendFile(form, "photo", { uri: p.uri, name: "photo.jpg", type: "image/jpeg" });
          if (p.caption.trim()) form.append("caption", p.caption.trim());
          await apiUpload(photosPath(kind, recordId), form, session?.token, session?.familyGroupId);
          patch(p.key, { state: "done" });
        } catch (err) {
          patch(p.key, { state: "failed", problem: errorText(err, "That photo didn't go.") });
          return false;
        }
      }
      return true;
    } finally {
      setSending(false);
    }
  }, [patch, session?.token, session?.familyGroupId]);

  return { queue, sending, choose, remove, reset, caption, send };
}

export type PhotoQueueState = ReturnType<typeof usePhotoQueue>;

/** The list of photos about to be added: a picture, an optional caption, a way to take one out. */
export function PhotoQueue({ state, have = 0 }: { state: PhotoQueueState; have?: number }) {
  const { colors } = useTheme();
  const { queue, sending, choose, remove, caption } = state;
  const room = roomLeft(have, queue.length);
  const line = queueLine(queue);
  return (
    <View style={{ marginBottom: 12 }}>
      <Body tone="secondary" style={{ marginBottom: 6 }}>Photos</Body>
      {queue.map((p, n) => (
        <Appear key={p.key} index={n} style={{ flexDirection: "row", gap: 12, alignItems: "center", marginBottom: 10 }}>
          <View style={{ width: 64, height: 64, borderRadius: 14, overflow: "hidden", backgroundColor: colors["surface-2"] }}>
            <Image source={{ uri: p.uri }} accessibilityIgnoresInvertColors style={{ width: 64, height: 64, opacity: p.state === "sending" ? 0.5 : 1 }} />
            {p.state === "sending" ? <ActivityIndicator style={{ position: "absolute", top: 22, left: 22 }} /> : null}
            {p.state === "done" ? (
              <Pop style={{ position: "absolute", right: 4, bottom: 4, width: 22, height: 22, borderRadius: 11, backgroundColor: colors.text, alignItems: "center", justifyContent: "center" }}>
                <Check size={14} color={colors.bg} strokeWidth={3} />
              </Pop>
            ) : null}
          </View>
          <View style={{ flex: 1 }}>
            <TextInput value={p.caption} onChangeText={(t) => caption(p.key, t)} editable={p.state !== "done" && p.state !== "sending"} maxLength={200}
              placeholder="Add a caption" placeholderTextColor={colors["text-muted"]} accessibilityLabel={`Caption for photo ${n + 1}`}
              style={{ minHeight: 44, borderRadius: 12, borderWidth: 1, borderColor: colors.border, paddingHorizontal: 12, color: colors.text, fontFamily: FONT.body, fontSize: 15 }} />
            {p.state === "failed" ? <Text style={{ color: colors.danger, fontFamily: FONT.body, fontSize: 13, marginTop: 4 }}>{p.problem || "Didn't go."}</Text> : null}
          </View>
          {p.state === "done" || p.state === "sending" ? null : <IconButton icon={X} label={`Remove photo ${n + 1}`} onPress={() => remove(p.key)} />}
        </Appear>
      ))}
      {room > 0 ? (
        <Tap accessibilityRole="button" accessibilityLabel={queue.length ? "Add more photos" : "Add photos"} disabled={sending} onPress={() => void choose(room)}
          style={{ minHeight: 48, flexDirection: "row", gap: 8, alignItems: "center", justifyContent: "center", borderRadius: 14, borderWidth: 1, borderStyle: "dashed", borderColor: colors.border }}>
          <ImagePlus size={20} color={colors.text} strokeWidth={1.75} />
          <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 15 }}>{queue.length ? "Add more photos" : "Add photos"}</Text>
        </Tap>
      ) : null}
      {line ? <Meta style={{ marginTop: 8 }}>{line}</Meta> : null}
    </View>
  );
}

/** A record's photos as a row of thumbnails: a tap opens them full screen; whoever added the record can add more or remove. */
export function RecordPhotoStrip({ kind, recordId, photos, canEdit, onChanged }: {
  kind: RecordKind; recordId: string; photos: RecordPhoto[]; canEdit: boolean; onChanged: () => void;
}) {
  const { colors } = useTheme();
  const toast = useToast();
  const state = usePhotoQueue();
  const [open, setOpen] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const room = roomLeft(photos.length, state.queue.length);
  if (!photos.length && !canEdit) return null;

  async function pick() {
    await state.choose(roomLeft(photos.length, state.queue.length));
    setAdding(true);
  }
  async function add() {
    const ok = await state.send(kind, recordId);
    onChanged();
    if (ok) {
      toast("Photos added");
      setAdding(false);
      state.reset();
    }
  }
  function closeAdding() {
    setAdding(false);
    state.reset();
  }

  return (
    <>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginHorizontal: -16 }} contentContainerStyle={{ gap: 10, paddingHorizontal: 16 }}>
        {photos.map((p, n) => (
          <Appear key={p.id} index={n}>
            <Tap accessibilityRole="imagebutton" accessibilityLabel={p.caption || `Photo ${n + 1} of ${photos.length}`} to={0.97} onPress={() => setOpen(n)}>
              <ServerImage path={photoPath(kind, recordId, p.id)} resizeMode="cover" accessibilityIgnoresInvertColors
                style={{ width: THUMB, height: THUMB, borderRadius: 16, backgroundColor: colors["surface-2"] }} />
            </Tap>
          </Appear>
        ))}
        {canEdit && room > 0 ? (
          <Tap accessibilityRole="button" accessibilityLabel="Add photos" onPress={() => void pick()}
            style={{ width: THUMB, height: THUMB, borderRadius: 16, borderWidth: 1, borderStyle: "dashed", borderColor: colors.border, alignItems: "center", justifyContent: "center", gap: 6 }}>
            <ImagePlus size={24} color={colors.text} strokeWidth={1.5} />
            <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 13 }}>Add photos</Text>
          </Tap>
        ) : null}
      </ScrollView>
      {open !== null ? (
        <PhotoGallery kind={kind} recordId={recordId} photos={photos} start={open} canEdit={canEdit} onClose={() => setOpen(null)} onRemoved={onChanged} />
      ) : null}
      <Sheet open={adding} title="Add photos" onClose={closeAdding}>
        <PhotoQueue state={state} have={photos.length} />
        <PrimaryButton label={state.queue.some((p) => p.state === "failed") ? "Try again" : "Add"} busy={state.sending} disabled={!toSend(state.queue).length} onPress={() => void add()} />
      </Sheet>
    </>
  );
}

/** Photos full screen, one to a page, swiped sideways; the caption and place in the set sit underneath. */
export function PhotoGallery({ kind, recordId, photos, start, canEdit, onClose, onRemoved }: {
  kind: RecordKind; recordId: string; photos: RecordPhoto[]; start: number; canEdit: boolean; onClose: () => void; onRemoved: () => void;
}) {
  const { width, height } = useWindowDimensions();
  const { call } = useSession();
  const toast = useToast();
  const [index, setIndex] = useState(Math.min(start, Math.max(0, photos.length - 1)));
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const current = photos[index];

  async function remove() {
    if (!current) return;
    setBusy(true);
    try {
      await call(photoPath(kind, recordId, current.id), { method: "DELETE" });
      toast("Photo removed");
      setAsking(false);
      onRemoved();
      if (photos.length <= 1) onClose();
      else setIndex((i) => Math.max(0, Math.min(i, photos.length - 2)));
    } catch (err) {
      toast(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal visible transparent animationType="fade" onRequestClose={onClose} statusBarTranslucent>
      <View style={{ flex: 1, backgroundColor: "rgba(0,0,0,0.97)" }}>
        <ScrollView key={`${width}-${photos.length}`} horizontal pagingEnabled showsHorizontalScrollIndicator={false} contentOffset={{ x: index * width, y: 0 }}
          onMomentumScrollEnd={(e) => { setIndex(Math.round(e.nativeEvent.contentOffset.x / width)); setAsking(false); }}>
          {photos.map((p, n) => (
            <View key={p.id} style={{ width, height, alignItems: "center", justifyContent: "center" }}>
              {Math.abs(n - index) <= 1 ? (
                <ServerImage path={photoPath(kind, recordId, p.id, p.full_available ? "full" : "preview")} resizeMode="contain" accessibilityIgnoresInvertColors
                  accessibilityLabel={p.caption || `Photo ${n + 1} of ${photos.length}`} style={{ width, height: height * 0.78 }} />
              ) : null}
            </View>
          ))}
        </ScrollView>
        <View style={{ position: "absolute", top: 36, right: 8, flexDirection: "row" }}>
          {canEdit ? <IconButton icon={Trash2} label="Remove this photo" onPress={() => setAsking(true)} /> : null}
          <IconButton icon={X} label="Close" onPress={onClose} />
        </View>
        <View style={{ position: "absolute", left: 0, right: 0, bottom: 0, paddingHorizontal: 20, paddingBottom: 36, paddingTop: 16, backgroundColor: "rgba(0,0,0,0.55)" }}>
          {asking ? (
            <View style={{ gap: 10 }}>
              <Text style={{ color: "#fff", fontFamily: FONT.strong, fontSize: 16 }}>Remove this photo?</Text>
              <SecondaryButton danger label={busy ? "Removing…" : "Remove"} disabled={busy} onPress={() => void remove()} />
              <SecondaryButton label="Keep it" onPress={() => setAsking(false)} />
            </View>
          ) : (
            <>
              {current?.caption ? <Text style={{ color: "#fff", fontFamily: FONT.body, fontSize: 16, lineHeight: 23 }}>{current.caption}</Text> : null}
              <Text style={{ color: "rgba(255,255,255,0.7)", fontFamily: FONT.body, fontSize: 13, marginTop: 4 }}>{index + 1} of {photos.length}</Text>
            </>
          )}
        </View>
      </View>
    </Modal>
  );
}
