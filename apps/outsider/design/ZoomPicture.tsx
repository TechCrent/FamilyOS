import { type ReactNode, useMemo, useRef, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, View, type ImageStyle, type LayoutChangeEvent, type NativeSyntheticEvent, type ImageLoadEventData } from "react-native";

const ZOOM = 2.5;
const DOUBLE_TAP_MS = 300;

/** The picture's own size: phones and browsers say it differently. */
function sizeOf(e: NativeSyntheticEvent<ImageLoadEventData>): { w: number; h: number } {
  const n = e.nativeEvent as Partial<ImageLoadEventData> & { target?: { naturalWidth?: number; naturalHeight?: number } };
  return { w: n.source?.width ?? n.target?.naturalWidth ?? 0, h: n.source?.height ?? n.target?.naturalHeight ?? 0 };
}

/** A picture fitted to the space: double-tap to zoom in and drag around, double-tap again to fit. */
export function ZoomPicture({ title, picture }: {
  title: string;
  picture: (style: ImageStyle, onLoad: (e: NativeSyntheticEvent<ImageLoadEventData>) => void) => ReactNode;
}) {
  const [area, setArea] = useState({ w: 0, h: 0 });
  const [dims, setDims] = useState<{ w: number; h: number } | null>(null);
  const [zoomed, setZoomed] = useState(false);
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
    if (now - lastTap.current < DOUBLE_TAP_MS) setZoomed((z) => !z);
    lastTap.current = now;
  }

  const w = zoomed ? fit.w * ZOOM : fit.w;
  const h = zoomed ? fit.h * ZOOM : fit.h;
  const shown = (
    <Pressable onPress={tap} accessibilityRole="image" accessibilityLabel={`${title}. Double-tap to ${zoomed ? "fit the screen" : "zoom in"}.`}>
      {picture({ width: w, height: h }, (e) => { const s = sizeOf(e); if (s.w) setDims(s); })}
    </Pressable>
  );

  return (
    <View style={{ flex: 1 }} onLayout={(e: LayoutChangeEvent) => setArea({ w: e.nativeEvent.layout.width, h: e.nativeEvent.layout.height })}>
      {!area.w ? null : zoomed ? (
        // Zoomed in: drag around in both directions, starting from the middle.
        <ScrollView horizontal bounces={false} contentContainerStyle={{ minWidth: area.w }}
          onContentSizeChange={(cw) => across.current?.scrollTo({ x: Math.max(0, (cw - area.w) / 2), animated: false })} ref={across}>
          <ScrollView bounces={false} contentContainerStyle={{ minHeight: area.h, justifyContent: "center" }} ref={down}
            onContentSizeChange={(_w, ch) => down.current?.scrollTo({ y: Math.max(0, (ch - area.h) / 2), animated: false })}>{shown}</ScrollView>
        </ScrollView>
      ) : (
        <View style={{ flex: 1, alignItems: "center", justifyContent: "center" }}>
          {shown}
          {!dims ? <ActivityIndicator color="#FFFFFF" style={{ position: "absolute" }} pointerEvents="none" /> : null}
        </View>
      )}
    </View>
  );
}
