import { useMemo, useRef, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, Text, View, type LayoutChangeEvent } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { ArrowLeft, Download, Forward, Share2 } from "lucide-react-native";
import { FONT } from "@/design/fonts";
import { useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { ServerImage } from "@/design/ServerImage";
import { fetchDocument, openOrShare, saveToPhone } from "@/lib/fileSave";
import { askForward } from "@/lib/outbox";
import { useSession } from "@/lib/session";

const ZOOM = 2.5;

function Action({ icon: Icon, label, onPress }: { icon: typeof Download; label: string; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={label} style={{ alignItems: "center", gap: 4, minWidth: 72, paddingVertical: 6 }}>
      <Icon size={22} color="#FFFFFF" />
      <Text style={{ color: "#FFFFFF", fontFamily: FONT.body, fontSize: 12 }}>{label}</Text>
    </Pressable>
  );
}

/**
 * A photo from a chat, full screen: double-tap to zoom in and drag
 * around, double-tap again to fit. Save it to the phone, share it, or forward it to another chat.
 * Fetched with the session's token, as everywhere else.
 */
export default function PhotoViewer() {
  const { conversationId, messageId, documentId, title, filename, contentType } = useLocalSearchParams<{
    conversationId?: string; messageId?: string; documentId: string; title?: string; filename?: string; contentType?: string;
  }>();
  const insets = useSafeAreaInsets();
  const { session } = useSession();
  const toast = useToast();
  const [area, setArea] = useState({ w: 0, h: 0 });
  const [dims, setDims] = useState<{ w: number; h: number } | null>(null);
  const [zoomed, setZoomed] = useState(false);
  const [busy, setBusy] = useState(false);
  const lastTap = useRef(0);
  const across = useRef<ScrollView>(null);
  const down = useRef<ScrollView>(null);

  const fit = useMemo(() => {
    if (!dims || !area.w) return { w: area.w, h: area.h };
    const s = Math.min(area.w / dims.w, area.h / dims.h);
    return { w: dims.w * s, h: dims.h * s };
  }, [dims, area]);

  function tap() {
    const now = Date.now();
    if (now - lastTap.current < 300) setZoomed((z) => !z);
    lastTap.current = now;
  }

  async function get(how: "save" | "share") {
    if (busy) return;
    setBusy(true);
    try {
      const local = await fetchDocument(documentId, filename || title || "photo.jpg", session);
      if (how === "save") {
        const where = await saveToPhone(local, filename || "photo.jpg", contentType || "image/jpeg", title || undefined);
        if (where) toast(`Saved to ${where}`);
      } else await openOrShare(local, contentType || "image/jpeg", title || "Photo");
    } catch (err) {
      toast(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const w = zoomed ? fit.w * ZOOM : fit.w;
  const h = zoomed ? fit.h * ZOOM : fit.h;
  const picture = (
    <Pressable onPress={tap} accessibilityRole="image" accessibilityLabel={`${title || "Photo"}. Double-tap to ${zoomed ? "fit the screen" : "zoom in"}.`}>
      <ServerImage path={`/documents/${documentId}/download/`} style={{ width: w, height: h }} resizeMode="contain"
        onLoad={(e) => setDims({ w: e.nativeEvent.source.width, h: e.nativeEvent.source.height })} />
    </Pressable>
  );

  return (
    <View style={{ flex: 1, backgroundColor: "#000000" }}>
      <View style={{ paddingTop: insets.top + 6, paddingHorizontal: 8, paddingBottom: 8, flexDirection: "row", alignItems: "center", gap: 8 }}>
        <Pressable onPress={() => router.back()} accessibilityRole="button" accessibilityLabel="Back" hitSlop={8}
          style={{ width: 44, height: 44, alignItems: "center", justifyContent: "center" }}>
          <ArrowLeft size={24} color="#FFFFFF" />
        </Pressable>
        <Text numberOfLines={1} style={{ flex: 1, color: "#FFFFFF", fontFamily: FONT.strong, fontSize: 15 }}>{title || "Photo"}</Text>
        {busy ? <ActivityIndicator color="#FFFFFF" /> : null}
      </View>

      <View style={{ flex: 1 }} onLayout={(e: LayoutChangeEvent) => setArea({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}>
        {!area.w ? null : zoomed ? (
          // Zoomed in: drag around in both directions, starting from the middle.
          <ScrollView horizontal bounces={false} contentContainerStyle={{ minWidth: area.w }}
            onContentSizeChange={(cw) => across.current?.scrollTo({ x: Math.max(0, (cw - area.w) / 2), animated: false })} ref={across}>
            <ScrollView bounces={false} contentContainerStyle={{ minHeight: area.h, justifyContent: "center" }} ref={down}
              onContentSizeChange={(_w, ch) => down.current?.scrollTo({ y: Math.max(0, (ch - area.h) / 2), animated: false })}>{picture}</ScrollView>
          </ScrollView>
        ) : (
          <View style={{ flex: 1, alignItems: "center", justifyContent: "center" }}>
            {picture}
            {!dims ? <ActivityIndicator color="#FFFFFF" style={{ position: "absolute" }} /> : null}
          </View>
        )}
      </View>

      <View style={{ flexDirection: "row", justifyContent: "space-around", paddingTop: 10, paddingBottom: insets.bottom + 12, borderTopWidth: 1, borderTopColor: "rgba(255,255,255,0.15)" }}>
        <Action icon={Download} label="Save" onPress={() => void get("save")} />
        <Action icon={Share2} label="Share" onPress={() => void get("share")} />
        {conversationId && messageId ? (
          <Action icon={Forward} label="Forward" onPress={() => { askForward(conversationId, messageId); router.back(); }} />
        ) : null}
      </View>
    </View>
  );
}
