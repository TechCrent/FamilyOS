import { useEffect, useMemo, useRef, useState } from "react";
import { ActivityIndicator, Image, KeyboardAvoidingView, PanResponder, Platform, Pressable, ScrollView, Text, TextInput, View, type LayoutChangeEvent } from "react-native";
import { router } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import * as ImagePicker from "expo-image-picker";
import { manipulateAsync, SaveFormat } from "expo-image-manipulator";
import { captureRef } from "react-native-view-shot";
import Svg, { Path } from "react-native-svg";
import { Check, Crop, Pencil, Plus, RotateCw, SendHorizontal, Smile, Trash2, Type, Undo2, X } from "lucide-react-native";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { sendToChat } from "@/lib/chatSend";
import { markSent, takeOutgoing, type Outgoing, type Picked } from "@/lib/outbox";
import { useSession } from "@/lib/session";

/*
 * Sending photos (a full-screen preview
 * where each photo can be cropped, turned, drawn on, written on and given stickers, with its own
 * caption, before it goes. Up to ten at once; Standard shrinks them for a quick send, HD keeps the
 * detail. Drawings, words and stickers are baked into the photo when it's sent (or before a crop).
 */

const MAX_PHOTOS = 10;
const COLOURS = ["#FFFFFF", "#111111", "#E53935", "#C9A227", "#43A047", "#1E88E5", "#FDD835"];
const STICKERS = ["😀", "😂", "😍", "🥰", "😎", "🤔", "😢", "😡", "👍", "👏", "🙏", "💪", "🎉", "🎂", "❤️", "🔥",
  "⭐", "✅", "❌", "⚠️", "📍", "🏠", "🚗", "✈️", "📅", "💰", "🎁", "🌹", "☀️", "🌧️", "🍲", "☕"];
const ASPECTS: { id: string; label: string; ratio: number | null }[] = [
  { id: "free", label: "Free", ratio: null },
  { id: "square", label: "Square", ratio: 1 },
  { id: "4:3", label: "4:3", ratio: 4 / 3 },
  { id: "16:9", label: "16:9", ratio: 16 / 9 },
];

type Stroke = { kind: "stroke"; id: string; colour: string; width: number; points: [number, number][] };
type Label = { kind: "text" | "sticker"; id: string; text: string; colour: string; x: number; y: number; size: number };
type Mark = Stroke | Label;
type Photo = { uri: string; width: number; height: number; caption: string; marks: Mark[] };
type Tool = "none" | "crop" | "draw" | "text" | "sticker";
type Rect = { x: number; y: number; w: number; h: number };

const uid = () => Math.random().toString(36).slice(2);
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

function sizeOf(uri: string): Promise<{ width: number; height: number }> {
  return new Promise((resolve) => Image.getSize(uri, (width, height) => resolve({ width, height }), () => resolve({ width: 1000, height: 1000 })));
}

async function toPhoto(p: Picked): Promise<Photo> {
  const dims = p.width && p.height ? { width: p.width, height: p.height } : await sizeOf(p.uri);
  return { uri: p.uri, ...dims, caption: "", marks: [] };
}

function pathOf(points: [number, number][], w: number, h: number) {
  return points.map(([x, y], i) => `${i ? "L" : "M"}${(x * w).toFixed(1)} ${(y * h).toFixed(1)}`).join(" ");
}

/** A word or sticker on the photo: drag it anywhere; tap it to choose it (then the bin removes it). */
function Movable({ mark, box, chosen, onMove, onChoose }: {
  mark: Label; box: { w: number; h: number }; chosen: boolean; onMove: (x: number, y: number) => void; onChoose: () => void;
}) {
  const start = useRef({ x: 0, y: 0 });
  const latest = useRef({ mark, box, onMove, onChoose });
  latest.current = { mark, box, onMove, onChoose };
  const pan = useRef(PanResponder.create({
    onStartShouldSetPanResponder: () => true,
    onPanResponderGrant: () => {
      start.current = { x: latest.current.mark.x, y: latest.current.mark.y };
      latest.current.onChoose();
    },
    onPanResponderMove: (_e, g) => {
      const { box: b } = latest.current;
      latest.current.onMove(clamp(start.current.x + g.dx / b.w, 0, 1), clamp(start.current.y + g.dy / b.h, 0, 1));
    },
  })).current;
  const fontSize = mark.size * box.w;
  return (
    <View {...pan.panHandlers} style={{ position: "absolute", left: mark.x * box.w, top: mark.y * box.h, transform: [{ translateX: -fontSize }, { translateY: -fontSize * 0.7 }],
      paddingHorizontal: 6, borderRadius: 6, borderWidth: chosen ? 1 : 0, borderColor: "#FFFFFF", borderStyle: "dashed" }}>
      <Text style={{ color: mark.colour, fontSize, fontFamily: mark.kind === "text" ? FONT.strong : undefined,
        textShadowColor: "rgba(0,0,0,0.6)", textShadowRadius: mark.kind === "text" ? 4 : 0 }}>{mark.text}</Text>
    </View>
  );
}

/** The crop frame: drag inside to move it, drag a corner to size it (kept to the chosen shape). */
function CropFrame({ rect, box, ratio, pixel, onChange }: {
  rect: Rect; box: { w: number; h: number }; ratio: number | null; pixel: { w: number; h: number }; onChange: (r: Rect) => void;
}) {
  const latest = useRef({ rect, box, ratio, pixel, onChange });
  latest.current = { rect, box, ratio, pixel, onChange };
  const start = useRef(rect);
  const make = (part: "move" | "tl" | "br") => PanResponder.create({
    onStartShouldSetPanResponder: () => true,
    onPanResponderGrant: () => { start.current = latest.current.rect; },
    onPanResponderMove: (_e, g) => {
      const { box: b, ratio: r, pixel: px } = latest.current;
      const s = start.current;
      const dx = g.dx / b.w, dy = g.dy / b.h;
      let next: Rect;
      if (part === "move") next = { ...s, x: clamp(s.x + dx, 0, 1 - s.w), y: clamp(s.y + dy, 0, 1 - s.h) };
      else if (part === "br") next = { ...s, w: clamp(s.w + dx, 0.1, 1 - s.x), h: clamp(s.h + dy, 0.1, 1 - s.y) };
      else {
        const x = clamp(s.x + dx, 0, s.x + s.w - 0.1), y = clamp(s.y + dy, 0, s.y + s.h - 0.1);
        next = { x, y, w: s.w + (s.x - x), h: s.h + (s.y - y) };
      }
      if (r && part !== "move") {
        // Keep the shape: height follows width, in the photo's own pixels.
        const h = (next.w * px.w) / r / px.h;
        if (part === "br") next.h = Math.min(h, 1 - next.y);
        else { const bottom = s.y + s.h; next.h = Math.min(h, bottom); next.y = bottom - next.h; }
        next.w = (next.h * px.h * r) / px.w;
      }
      latest.current.onChange(next);
    },
  });
  const pans = useRef({ move: make("move"), tl: make("tl"), br: make("br") }).current;
  const L = rect.x * box.w, T = rect.y * box.h, W = rect.w * box.w, H = rect.h * box.h;
  const shade = "rgba(0,0,0,0.55)";
  return (
    <>
      <View pointerEvents="none" style={{ position: "absolute", left: 0, top: 0, right: 0, height: T, backgroundColor: shade }} />
      <View pointerEvents="none" style={{ position: "absolute", left: 0, top: T + H, right: 0, bottom: 0, backgroundColor: shade }} />
      <View pointerEvents="none" style={{ position: "absolute", left: 0, top: T, width: L, height: H, backgroundColor: shade }} />
      <View pointerEvents="none" style={{ position: "absolute", left: L + W, top: T, right: 0, height: H, backgroundColor: shade }} />
      <View {...pans.move.panHandlers} style={{ position: "absolute", left: L, top: T, width: W, height: H, borderWidth: 2, borderColor: "#FFFFFF" }} />
      <View {...pans.tl.panHandlers} accessibilityLabel="Crop corner, top left" style={{ position: "absolute", left: L - 16, top: T - 16, width: 32, height: 32, borderRadius: 16, backgroundColor: "#FFFFFF" }} />
      <View {...pans.br.panHandlers} accessibilityLabel="Crop corner, bottom right" style={{ position: "absolute", left: L + W - 16, top: T + H - 16, width: 32, height: 32, borderRadius: 16, backgroundColor: "#FFFFFF" }} />
    </>
  );
}

function ToolButton({ icon: Icon, label, active, onPress }: { icon: typeof Crop; label: string; active?: boolean; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={label} accessibilityState={{ selected: Boolean(active) }} hitSlop={6}
      style={{ width: 42, height: 42, borderRadius: 21, alignItems: "center", justifyContent: "center", backgroundColor: active ? "rgba(255,255,255,0.28)" : "rgba(255,255,255,0.1)" }}>
      <Icon size={20} color="#FFFFFF" />
    </Pressable>
  );
}

function Swatches({ value, onChange }: { value: string; onChange: (c: string) => void }) {
  return (
    <View style={{ flexDirection: "row", gap: 10, justifyContent: "center", paddingVertical: 8 }}>
      {COLOURS.map((c) => (
        <Pressable key={c} onPress={() => onChange(c)} accessibilityRole="button" accessibilityLabel={`Colour ${c}`} accessibilityState={{ selected: c === value }}
          style={{ width: 28, height: 28, borderRadius: 14, backgroundColor: c, borderWidth: c === value ? 3 : 1, borderColor: c === value ? "#FFFFFF" : "rgba(255,255,255,0.4)" }} />
      ))}
    </View>
  );
}

export default function ComposePhotos() {
  const insets = useSafeAreaInsets();
  const { colors } = useTheme();
  const { call, session } = useSession();
  const toast = useToast();
  const [job] = useState<Outgoing | null>(() => takeOutgoing());
  const [photos, setPhotos] = useState<Photo[]>([]);
  const [active, setActive] = useState(0);
  const [tool, setTool] = useState<Tool>("none");
  const [colour, setColour] = useState(COLOURS[0]);
  const [hd, setHd] = useState(false);
  const [area, setArea] = useState({ w: 0, h: 0 });
  const [chosen, setChosen] = useState<string | null>(null);
  const [writing, setWriting] = useState("");
  const [aspect, setAspect] = useState(ASPECTS[0]);
  const [crop, setCrop] = useState<Rect>({ x: 0.05, y: 0.05, w: 0.9, h: 0.9 });
  const [busy, setBusy] = useState<string | null>(null);
  const stage = useRef<View>(null);
  const origin = useRef({ x: 0, y: 0 });
  const drawing = useRef<Stroke | null>(null);

  useEffect(() => {
    if (!job) {
      router.back();
      return;
    }
    void Promise.all(job.items.slice(0, MAX_PHOTOS).map(toPhoto)).then(setPhotos);
  }, [job]);

  const photo = photos[active];
  // The photo drawn as large as fits, keeping its shape.
  const box = useMemo(() => {
    if (!photo || !area.w || !area.h) return { w: 0, h: 0 };
    const scale = Math.min(area.w / photo.width, area.h / photo.height);
    return { w: photo.width * scale, h: photo.height * scale };
  }, [photo, area]);

  function update(fn: (p: Photo) => Photo, index = active) {
    setPhotos((all) => all.map((p, i) => (i === index ? fn(p) : p)));
  }

  /** Bake drawings, words and stickers into the photo itself, at its own size. */
  async function flatten(p: Photo): Promise<Photo> {
    if (!p.marks.length || !stage.current) return p;
    const uri = await captureRef(stage, { format: "jpg", quality: 0.95, width: p.width, height: p.height, result: "tmpfile" });
    return { ...p, uri, marks: [] };
  }

  async function settleActive(): Promise<Photo[]> {
    if (!photo?.marks.length) return photos;
    const flat = await flatten(photo);
    const next = photos.map((p, i) => (i === active ? flat : p));
    setPhotos(next);
    return next;
  }

  async function choose(i: number) {
    if (i === active) return;
    setTool("none");
    setChosen(null);
    await settleActive();
    setActive(i);
  }

  async function rotate() {
    if (!photo) return;
    setBusy("Turning…");
    try {
      const flat = await flatten(photo);
      const r = await manipulateAsync(flat.uri, [{ rotate: 90 }], { compress: 1, format: SaveFormat.JPEG });
      update(() => ({ ...flat, uri: r.uri, width: r.width, height: r.height }));
    } catch {
      toast("That photo couldn't be turned.");
    } finally {
      setBusy(null);
    }
  }

  async function startCrop() {
    if (!photo) return;
    setChosen(null);
    setAspect(ASPECTS[0]);
    setCrop({ x: 0.05, y: 0.05, w: 0.9, h: 0.9 });
    setTool("crop");
  }

  function pickAspect(a: (typeof ASPECTS)[number]) {
    setAspect(a);
    if (!a.ratio || !photo) return;
    // The largest frame of that shape that fits, centred.
    let w = 0.9, h = (w * photo.width) / a.ratio / photo.height;
    if (h > 0.9) { h = 0.9; w = (h * photo.height * a.ratio) / photo.width; }
    setCrop({ x: (1 - w) / 2, y: (1 - h) / 2, w, h });
  }

  async function applyCrop() {
    if (!photo) return;
    setBusy("Cropping…");
    try {
      const flat = await flatten(photo);
      const r = await manipulateAsync(flat.uri, [{ crop: {
        originX: Math.round(crop.x * flat.width), originY: Math.round(crop.y * flat.height),
        width: Math.round(crop.w * flat.width), height: Math.round(crop.h * flat.height),
      } }], { compress: 1, format: SaveFormat.JPEG });
      update(() => ({ ...flat, uri: r.uri, width: r.width, height: r.height }));
      setTool("none");
    } catch {
      toast("That photo couldn't be cropped.");
    } finally {
      setBusy(null);
    }
  }

  const drawPan = useRef(PanResponder.create({
    onStartShouldSetPanResponder: () => true,
    onPanResponderGrant: (e) => {
      const { pageX, pageY } = e.nativeEvent;
      drawing.current = { kind: "stroke", id: uid(), colour: colourRef.current, width: 0.012, points: [toLocal(pageX, pageY)] };
      redraw();
    },
    onPanResponderMove: (e) => {
      if (!drawing.current) return;
      const { pageX, pageY } = e.nativeEvent;
      drawing.current.points.push(toLocal(pageX, pageY));
      redraw();
    },
    onPanResponderRelease: () => finishStroke(),
    onPanResponderTerminate: () => finishStroke(),
  })).current;
  const colourRef = useRef(colour);
  colourRef.current = colour;
  const boxRef = useRef(box);
  boxRef.current = box;
  const [, setTick] = useState(0);
  const redraw = () => setTick((t) => t + 1);
  function toLocal(pageX: number, pageY: number): [number, number] {
    const b = boxRef.current;
    return [clamp((pageX - origin.current.x) / (b.w || 1), 0, 1), clamp((pageY - origin.current.y) / (b.h || 1), 0, 1)];
  }
  const activeRef = useRef(active);
  activeRef.current = active;
  function finishStroke() {
    const s = drawing.current;
    drawing.current = null;
    if (s && s.points.length > 1) update((p) => ({ ...p, marks: [...p.marks, s] }), activeRef.current);
    redraw();
  }

  function measureStage() {
    stage.current?.measureInWindow((x, y) => { origin.current = { x, y }; });
  }

  function addLabel(kind: "text" | "sticker", text: string) {
    if (!text.trim()) return;
    const mark: Label = { kind, id: uid(), text: text.trim(), colour, x: 0.5, y: 0.45, size: kind === "text" ? 0.07 : 0.12 };
    update((p) => ({ ...p, marks: [...p.marks, mark] }));
    setChosen(mark.id);
  }

  function undo() {
    update((p) => ({ ...p, marks: p.marks.slice(0, -1) }));
    setChosen(null);
  }

  async function addMore() {
    const room = MAX_PHOTOS - photos.length;
    if (room <= 0) return toast(`Up to ${MAX_PHOTOS} photos at a time.`);
    const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 1, exif: false, allowsMultipleSelection: true, selectionLimit: room });
    if (r.canceled || !r.assets?.length) return;
    const more = await Promise.all(r.assets.map((a) => toPhoto({ uri: a.uri, name: a.fileName || "Photo.jpg", type: a.mimeType || "image/jpeg", width: a.width, height: a.height })));
    await settleActive();
    setPhotos((all) => [...all, ...more].slice(0, MAX_PHOTOS));
  }

  async function remove(i: number) {
    if (photos.length === 1) return router.back();
    setPhotos((all) => all.filter((_, j) => j !== i));
    setActive((a) => (a >= i && a > 0 ? a - 1 : a));
  }

  // One stamp per preview, so the same file sent another day is a new message.
  const batch = useRef(String(Date.now()));

  async function send() {
    if (!job || busy) return;
    setTool("none");
    setChosen(null);
    setBusy("Preparing…");
    const sentUris = new Set<string>();
    let ready: Photo[] = [];
    try {
      ready = await settleActive();
      const longest = hd ? 4096 : 1600;
      const stamp = new Date().toISOString().slice(0, 16).replace("T", " ").replace(":", ".");
      const items = await Promise.all(ready.map(async (p, i) => {
        const shrink = Math.max(p.width, p.height) > longest
          ? [{ resize: p.width >= p.height ? { width: longest } : { height: longest } }] : [];
        const r = await manipulateAsync(p.uri, shrink, { compress: hd ? 0.92 : 0.72, format: SaveFormat.JPEG });
        return { uri: r.uri, name: `Photo ${stamp}${ready.length > 1 ? ` (${i + 1})` : ""}.jpg`, type: "image/jpeg", caption: p.caption, key: `${batch.current}|${p.uri}` };
      }));
      await sendToChat({
        call, session, conversationId: job.conversationId, items, kind: "photo", replyToId: job.replyToId,
        onProgress: (done, total) => setBusy(total > 1 ? `Sending ${Math.min(done + 1, total)} of ${total}…` : "Sending…"),
        onItemSent: (i) => sentUris.add(ready[i].uri),
      });
      markSent(job.conversationId, job.replyToId);
      router.back();
    } catch (err) {
      setBusy(null);
      // What went stays sent and leaves the preview; Send again sends only the rest.
      if (sentUris.size) {
        setPhotos((all) => all.filter((p) => !sentUris.has(p.uri)));
        setActive(0);
        markSent(job.conversationId, job.replyToId);
        toast(`${sentUris.size} sent. ${errorText(err, "The rest couldn't be sent")}`);
      } else {
        toast(errorText(err, "The photos couldn't be sent"));
      }
    }
  }

  const strokes = (photo?.marks || []).filter((m): m is Stroke => m.kind === "stroke");
  const labels = (photo?.marks || []).filter((m): m is Label => m.kind !== "stroke");
  const live = drawing.current;

  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1, backgroundColor: "#000000" }}>
      {/* Top row: close, undo and remove, and the quality switch. Second row: the tools. */}
      <View style={{ paddingTop: insets.top + 6, paddingHorizontal: 12, flexDirection: "row", alignItems: "center", gap: 8 }}>
        <ToolButton icon={X} label="Close without sending" onPress={() => router.back()} />
        <View style={{ flex: 1 }} />
        {photo?.marks.length && tool !== "crop" ? <ToolButton icon={Undo2} label="Undo" onPress={undo} /> : null}
        {chosen && tool !== "crop" ? (
          <ToolButton icon={Trash2} label="Remove the chosen word or sticker" onPress={() => {
            update((p) => ({ ...p, marks: p.marks.filter((m) => m.id !== chosen) }));
            setChosen(null);
          }} />
        ) : null}
        <Pressable onPress={() => setHd((v) => !v)} accessibilityRole="switch" accessibilityState={{ checked: hd }}
          accessibilityLabel={hd ? "HD quality, on. Larger photos." : "HD quality, off. Standard size, sends faster."}
          style={{ paddingHorizontal: 10, height: 30, borderRadius: 8, justifyContent: "center", borderWidth: 1.5, borderColor: "#FFFFFF", backgroundColor: hd ? "#FFFFFF" : "transparent" }}>
          <Text style={{ color: hd ? "#000000" : "#FFFFFF", fontFamily: FONT.bold, fontSize: 12 }}>HD</Text>
        </Pressable>
      </View>
      <View style={{ paddingHorizontal: 12, paddingTop: 10, paddingBottom: 8, flexDirection: "row", justifyContent: "center", gap: 14 }}>
        <ToolButton icon={Crop} label="Crop" active={tool === "crop"} onPress={() => (tool === "crop" ? setTool("none") : void startCrop())} />
        <ToolButton icon={RotateCw} label="Turn a quarter" onPress={() => void rotate()} />
        <ToolButton icon={Pencil} label="Draw" active={tool === "draw"} onPress={() => { setChosen(null); setTool(tool === "draw" ? "none" : "draw"); measureStage(); }} />
        <ToolButton icon={Type} label="Add words" active={tool === "text"} onPress={() => { setWriting(""); setTool(tool === "text" ? "none" : "text"); }} />
        <ToolButton icon={Smile} label="Add a sticker" active={tool === "sticker"} onPress={() => setTool(tool === "sticker" ? "none" : "sticker")} />
      </View>

      {/* The photo, with what's been drawn and placed on it. */}
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center" }}
        onLayout={(e: LayoutChangeEvent) => setArea({ w: e.nativeEvent.layout.width - 16, h: e.nativeEvent.layout.height - 16 })}>
        {photo && box.w ? (
          <View ref={stage} collapsable={false} onLayout={measureStage} style={{ width: box.w, height: box.h }}
            {...(tool === "draw" ? drawPan.panHandlers : {})}>
            <Image source={{ uri: photo.uri }} style={{ width: box.w, height: box.h }} resizeMode="stretch" />
            <Svg pointerEvents="none" width={box.w} height={box.h} style={{ position: "absolute", left: 0, top: 0 }}>
              {[...strokes, ...(live ? [live] : [])].map((s) => (
                <Path key={s.id} d={pathOf(s.points, box.w, box.h)} stroke={s.colour} strokeWidth={s.width * box.w}
                  strokeLinecap="round" strokeLinejoin="round" fill="none" />
              ))}
            </Svg>
            {labels.map((m) => (
              <Movable key={m.id} mark={m} box={box} chosen={chosen === m.id}
                onChoose={() => setChosen(m.id)}
                onMove={(x, y) => update((p) => ({ ...p, marks: p.marks.map((k) => (k.id === m.id ? { ...k, x, y } : k)) }))} />
            ))}
            {tool === "crop" ? <CropFrame rect={crop} box={box} ratio={aspect.ratio} pixel={{ w: photo.width, h: photo.height }} onChange={setCrop} /> : null}
          </View>
        ) : <ActivityIndicator color="#FFFFFF" />}
        {busy ? (
          <View style={{ position: "absolute", alignItems: "center", gap: 10, padding: 18, borderRadius: 14, backgroundColor: "rgba(0,0,0,0.7)" }}>
            <ActivityIndicator color="#FFFFFF" />
            <Text style={{ color: "#FFFFFF", fontFamily: FONT.strong }}>{busy}</Text>
          </View>
        ) : null}
      </View>

      {/* The tool's own controls. */}
      {tool === "draw" ? <Swatches value={colour} onChange={setColour} /> : null}
      {tool === "crop" ? (
        <View style={{ paddingHorizontal: 12, gap: 8 }}>
          <View style={{ flexDirection: "row", gap: 8, justifyContent: "center" }}>
            {ASPECTS.map((a) => (
              <Pressable key={a.id} onPress={() => pickAspect(a)} accessibilityRole="button" accessibilityState={{ selected: aspect.id === a.id }}
                style={{ paddingHorizontal: 14, height: 34, borderRadius: 17, justifyContent: "center", backgroundColor: aspect.id === a.id ? "#FFFFFF" : "rgba(255,255,255,0.12)" }}>
                <Text style={{ color: aspect.id === a.id ? "#000000" : "#FFFFFF", fontFamily: FONT.strong, fontSize: 13 }}>{a.label}</Text>
              </Pressable>
            ))}
          </View>
          <View style={{ flexDirection: "row", gap: 10, justifyContent: "center", paddingBottom: 8 }}>
            <Pressable onPress={() => setTool("none")} accessibilityRole="button"
              style={{ paddingHorizontal: 20, height: 40, borderRadius: 20, justifyContent: "center", backgroundColor: "rgba(255,255,255,0.12)" }}>
              <Text style={{ color: "#FFFFFF", fontFamily: FONT.strong }}>Cancel</Text>
            </Pressable>
            <Pressable onPress={() => void applyCrop()} accessibilityRole="button"
              style={{ paddingHorizontal: 20, height: 40, borderRadius: 20, flexDirection: "row", alignItems: "center", gap: 6, backgroundColor: colors.accent }}>
              <Check size={18} color={colors["accent-text"]} />
              <Text style={{ color: colors["accent-text"], fontFamily: FONT.strong }}>Crop</Text>
            </Pressable>
          </View>
        </View>
      ) : null}
      {tool === "text" ? (
        <View style={{ paddingHorizontal: 12 }}>
          <Swatches value={colour} onChange={setColour} />
          <View style={{ flexDirection: "row", gap: 8, alignItems: "center", paddingBottom: 8 }}>
            <TextInput value={writing} onChangeText={setWriting} placeholder="Words to put on the photo" placeholderTextColor="rgba(255,255,255,0.5)"
              autoFocus accessibilityLabel="Words to put on the photo"
              style={{ flex: 1, minHeight: 44, borderRadius: 22, paddingHorizontal: 16, color: colour, fontFamily: FONT.strong, fontSize: 15, backgroundColor: "rgba(255,255,255,0.12)" }} />
            <ToolButton icon={Check} label="Put the words on the photo" onPress={() => { addLabel("text", writing); setWriting(""); setTool("none"); }} />
          </View>
        </View>
      ) : null}
      {tool === "sticker" ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "center", gap: 6, paddingHorizontal: 8, paddingBottom: 8, maxHeight: 180 }}>
          {STICKERS.map((s) => (
            <Pressable key={s} onPress={() => { addLabel("sticker", s); setTool("none"); }} accessibilityRole="button" accessibilityLabel={`Sticker ${s}`}
              style={{ width: 44, height: 44, alignItems: "center", justifyContent: "center" }}>
              <Text style={{ fontSize: 25 }}>{s}</Text>
            </Pressable>
          ))}
        </View>
      ) : null}

      {/* Bottom: the photos in this batch, then the caption and send. */}
      {tool === "none" || tool === "draw" ? (
        <View style={{ paddingBottom: insets.bottom + 10, paddingHorizontal: 12, gap: 10 }}>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8, paddingVertical: 2 }}>
            {photos.map((p, i) => (
              <Pressable key={`${p.uri}-${i}`} onPress={() => void choose(i)} onLongPress={() => void remove(i)}
                accessibilityRole="button" accessibilityLabel={`Photo ${i + 1} of ${photos.length}${i === active ? ", showing" : ""}. Press and hold to take it out.`}
                style={{ width: 52, height: 52, borderRadius: 8, overflow: "hidden", borderWidth: i === active ? 2 : 0, borderColor: colors.accent }}>
                <Image source={{ uri: p.uri }} style={{ width: 52, height: 52 }} />
              </Pressable>
            ))}
            {photos.length < MAX_PHOTOS ? (
              <Pressable onPress={() => void addMore()} accessibilityRole="button" accessibilityLabel="Add more photos"
                style={{ width: 52, height: 52, borderRadius: 8, alignItems: "center", justifyContent: "center", borderWidth: 1, borderColor: "rgba(255,255,255,0.4)" }}>
                <Plus size={22} color="#FFFFFF" />
              </Pressable>
            ) : null}
          </ScrollView>
          {job?.replyLabel ? <Text numberOfLines={1} style={{ color: "rgba(255,255,255,0.7)", fontFamily: FONT.body, fontSize: 12 }}>Replying to {job.replyLabel}</Text> : null}
          <View style={{ flexDirection: "row", alignItems: "flex-end", gap: 8 }}>
            <TextInput value={photo?.caption || ""} onChangeText={(t) => update((p) => ({ ...p, caption: t }))}
              placeholder="Add a caption…" placeholderTextColor="rgba(255,255,255,0.5)" multiline accessibilityLabel="Caption for this photo"
              style={{ flex: 1, minHeight: 46, maxHeight: 120, borderRadius: 23, paddingHorizontal: 16, paddingTop: 12, paddingBottom: 12,
                color: "#FFFFFF", fontFamily: FONT.body, fontSize: 15, backgroundColor: "rgba(255,255,255,0.12)" }} />
            <Pressable onPress={() => void send()} disabled={Boolean(busy) || !photos.length} accessibilityRole="button"
              accessibilityLabel={`Send ${photos.length} photo${photos.length === 1 ? "" : "s"} to ${job?.title || "the chat"}`}
              style={{ width: 50, height: 50, borderRadius: 25, alignItems: "center", justifyContent: "center", backgroundColor: colors.accent, opacity: busy ? 0.6 : 1 }}>
              <SendHorizontal size={22} color={colors["accent-text"]} />
            </Pressable>
          </View>
          <Text style={{ color: "rgba(255,255,255,0.6)", fontFamily: FONT.body, fontSize: 12 }}>To: {job?.title}</Text>
        </View>
      ) : null}
    </KeyboardAvoidingView>
  );
}
