/**
 * Seeing a file inside the app, before it is sent and after: photos with zoom, every page of a PDF,
 * and text. Any other kind opens in another app. The vault has its own viewer (design/VaultFiles.tsx).
 */
import { useEffect, useState } from "react";
import { ActivityIndicator, FlatList, Image, Modal, Pressable, ScrollView, Text, View, useWindowDimensions } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { X } from "lucide-react-native";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { IconButton, Meta, SecondaryButton } from "./ui";
import { ZoomPicture } from "./ZoomPicture";
import { errorText } from "@/lib/api";
import { sizeText } from "@/lib/documents";
import { extensionLabel, extensionOf, fileIcon, fileKind } from "@/lib/fileKinds";
import { openOrShare } from "@/lib/fileSave";
import { ON_WEB } from "@/lib/onWeb";
import { holdFile, openPdf, readText, type PdfPages } from "@/lib/previewFile";

export type PreviewFile = { uri: string; name: string; mimeType?: string | null; size?: number | null };
type Shape = "image" | "pdf" | "text" | "other";

const A4 = 210 / 297;
const MAX_PAGE_WIDTH = 900;

function shapeOf(f: PreviewFile): Shape {
  const kind = fileKind(f.name, f.mimeType);
  if (kind === "image" || kind === "pdf" || kind === "text") return kind;
  return extensionOf(f.name) === "csv" ? "text" : "other";
}

function PdfPage({ pages, index, width }: { pages: PdfPages; index: number; width: number }) {
  const [drawn, setDrawn] = useState<{ uri: string; ratio: number } | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    pages.page(index, width * 2).then((p) => { if (live) setDrawn(p); }, () => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [pages, index, width]);
  return (
    <View style={{ width, height: width / (drawn?.ratio || A4), marginBottom: 8, backgroundColor: "#FFFFFF", alignItems: "center", justifyContent: "center" }}>
      {drawn ? <Image source={{ uri: drawn.uri }} accessibilityLabel={`Page ${index + 1} of ${pages.count}`} style={{ width: "100%", height: "100%" }} />
        : failed ? <Text style={{ color: "#444444", fontFamily: FONT.body }}>This page couldn&apos;t be shown.</Text> : <ActivityIndicator color="#444444" />}
    </View>
  );
}

function Contents({ file }: { file: PreviewFile }) {
  const { width } = useWindowDimensions();
  const shape = shapeOf(file);
  const [pages, setPages] = useState<PdfPages | null>(null);
  const [text, setText] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(shape === "other" ? "This kind of file opens in another app." : null);

  useEffect(() => {
    let live = true;
    let opened: PdfPages | null = null;
    (async () => {
      try {
        if (shape === "pdf") {
          opened = await openPdf(file.uri);
          if (!live) return opened?.close();
          if (opened) setPages(opened);
          else setNote(ON_WEB ? "PDFs open in a new tab." : "This PDF opens in another app.");
        } else if (shape === "text") {
          const words = await readText(file.uri);
          if (!live) return;
          if (words === null) setNote("This file is too long to show here.");
          else setText(words);
        }
      } catch (err) {
        if (live) setNote(errorText(err, "This file couldn't be shown."));
      }
    })();
    return () => { live = false; opened?.close(); };
  }, [file.uri, shape]);

  if (note) {
    const Icon = fileIcon(file.name, file.mimeType);
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", gap: 14, padding: 24 }}>
        <Icon size={56} color="#FFFFFF" strokeWidth={1.25} />
        <Text style={{ color: "#FFFFFF", fontFamily: FONT.body, fontSize: 15, textAlign: "center" }}>{note}</Text>
      </View>
    );
  }
  if (shape === "image") {
    return (
      <ZoomPicture title={file.name} picture={(style, onLoad) => (
        <Image source={{ uri: file.uri }} style={style} resizeMode="contain" onLoad={onLoad} onError={() => setNote("This picture can't be shown here.")} />
      )} />
    );
  }
  if (pages) {
    const inner = Math.min(width - 16, MAX_PAGE_WIDTH);
    return (
      <FlatList data={Array.from({ length: pages.count }, (_, i) => i)} keyExtractor={String} initialNumToRender={2} windowSize={5} style={{ flex: 1 }}
        contentContainerStyle={{ alignItems: "center", paddingVertical: 8 }} renderItem={({ item }) => <PdfPage pages={pages} index={item} width={inner} />} />
    );
  }
  if (text !== null) {
    return (
      <ScrollView style={{ flex: 1, backgroundColor: "#FFFFFF" }} contentContainerStyle={{ padding: 16 }}>
        <Text selectable style={{ color: "#111111", fontFamily: FONT.body, fontSize: 15, lineHeight: 22 }}>{text || "This file is empty."}</Text>
      </ScrollView>
    );
  }
  return <ActivityIndicator style={{ flex: 1 }} color="#FFFFFF" />;
}

/** The file full screen, over whatever is open. */
export function FilePreview({ file, onClose }: { file: PreviewFile | null; onClose: () => void }) {
  const insets = useSafeAreaInsets();
  const [problem, setProblem] = useState<string | null>(null);
  const [held, setHeld] = useState<string | null>(null);
  const uri = file?.uri;
  useEffect(() => {
    setProblem(null);
    setHeld(null);
    if (!uri) return;
    let live = true;
    let letGo: (() => void) | null = null;
    holdFile(uri).then((h) => {
      if (!live) return h.letGo();
      letGo = h.letGo;
      setHeld(h.uri);
    }).catch(() => undefined);
    return () => { live = false; letGo?.(); };
  }, [uri]);
  return (
    <Modal visible={file !== null} transparent animationType="fade" onRequestClose={onClose} statusBarTranslucent>
      {file ? (
        <View style={{ flex: 1, backgroundColor: "#000000" }}>
          <View style={{ paddingTop: insets.top + 6, paddingLeft: 16, paddingRight: 8, paddingBottom: 8, flexDirection: "row", alignItems: "center", gap: 8 }}>
            <Text numberOfLines={1} style={{ flex: 1, color: "#FFFFFF", fontFamily: FONT.strong, fontSize: 15 }}>{file.name}</Text>
            <Pressable onPress={onClose} accessibilityRole="button" accessibilityLabel="Close the preview" hitSlop={8}
              style={{ width: 44, height: 44, alignItems: "center", justifyContent: "center" }}>
              <X size={24} color="#FFFFFF" />
            </Pressable>
          </View>
          <Contents key={file.uri} file={file} />
          {shapeOf(file) === "image" ? <View style={{ height: insets.bottom + 12 }} /> : (
            <View style={{ paddingHorizontal: 16, paddingTop: 10, paddingBottom: insets.bottom + 12, gap: 6 }}>
              {problem ? <Text style={{ color: "#FFFFFF", fontFamily: FONT.body }}>{problem}</Text> : null}
              <SecondaryButton label={ON_WEB ? "Open in a new tab" : "Open in another app"}
                onPress={() => void openOrShare(held ?? file.uri, file.mimeType || undefined, file.name).catch((e) => setProblem(errorText(e)))} />
            </View>
          )}
        </View>
      ) : null}
    </Modal>
  );
}

/** A file just chosen: a small picture or its icon, its name and size. Tap to see it in full. */
export function ChosenFile({ file, onRemove }: { file: PreviewFile; onRemove?: () => void }) {
  const { colors } = useTheme();
  const [open, setOpen] = useState(false);
  const [noThumb, setNoThumb] = useState(false);
  useEffect(() => setNoThumb(false), [file.uri]);
  const Icon = fileIcon(file.name, file.mimeType);
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 4 }}>
      <Pressable onPress={() => setOpen(true)} accessibilityRole="button" accessibilityLabel={`Preview ${file.name}`}
        style={({ pressed }) => ({ flex: 1, flexDirection: "row", alignItems: "center", gap: 12, opacity: pressed ? 0.6 : 1 })}>
        <View style={{ width: 56, height: 56, borderRadius: 12, overflow: "hidden", alignItems: "center", justifyContent: "center", backgroundColor: colors["surface-2"] }}>
          {shapeOf(file) === "image" && !noThumb
            ? <Image source={{ uri: file.uri }} accessibilityIgnoresInvertColors onError={() => setNoThumb(true)} style={{ width: 56, height: 56 }} />
            : <Icon size={26} color={colors.text} strokeWidth={1.75} />}
        </View>
        <View style={{ flex: 1 }}>
          <Text numberOfLines={2} style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 14 }}>{file.name}</Text>
          <Meta>{[extensionLabel(file.name) || null, file.size ? sizeText(file.size) : null, shapeOf(file) === "other" ? "Tap to open" : "Tap to preview"].filter(Boolean).join(" · ")}</Meta>
        </View>
      </Pressable>
      {onRemove ? <IconButton icon={X} label={`Take out ${file.name}`} onPress={onRemove} /> : null}
      <FilePreview file={open ? file : null} onClose={() => setOpen(false)} />
    </View>
  );
}
