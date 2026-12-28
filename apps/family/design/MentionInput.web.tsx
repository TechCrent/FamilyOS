import { useEffect, useLayoutEffect, useRef } from "react";
import { StyleSheet, Text, TextInput, View, useWindowDimensions, type TextStyle } from "react-native";
import { boxMaxHeight } from "@/lib/boxHeight";
import { mentionParts } from "@/lib/mentions";
import type { MentionInputProps } from "./MentionInput";

/** A browser text box doesn't grow with its words: size it to them (up to `max`, after which it scrolls). It is set
 *  straight on the element, not in state, so typing never waits on a re-render. */
function useFit(value: string) {
  const box = useRef<TextInput>(null);
  const fit = () => {
    const el = box.current as unknown as HTMLTextAreaElement | null;
    if (!el || el.tagName !== "TEXTAREA") return;
    el.style.height = "0px"; // measure the words alone, so it can shrink again too
    const edge = el.offsetHeight - el.clientHeight;
    el.style.height = `${el.scrollHeight + edge}px`;
  };
  useLayoutEffect(fit, [value]);
  // The width changing re-wraps the words.
  useEffect(() => {
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, []);
  return box;
}

/** In a browser a text box can't colour part of its own words, so while an @name is in the message the same words are
 *  drawn behind it, in step with it, and its own are see-through. Give it no `flex` in `style` (see MentionInput.tsx). */
export function MentionInput({ value, names, everyone, green, style, ...props }: MentionInputProps) {
  const behind = useRef<Text>(null);
  const field = useFit(value);
  const { height: windowHeight } = useWindowDimensions();
  const parts = mentionParts(value, names, everyone, null);
  const box = StyleSheet.flatten(style) as TextStyle;
  const { flex, minHeight, maxHeight: _ignored, borderRadius, borderWidth, borderColor, backgroundColor, ...words } = box;
  const max = boxMaxHeight({
    fontSize: box.fontSize ?? 15, lineHeight: box.lineHeight, fontScale: 1, windowHeight,
    padding: Number(box.paddingTop ?? box.paddingVertical ?? 0) + Number(box.paddingBottom ?? box.paddingVertical ?? 0),
  });
  if (!parts.some((p) => p.kind !== "plain")) return <TextInput ref={field} {...props} value={value} style={[box, { maxHeight: max }]} />;
  const edge = Number(borderWidth ?? 0) * 2;
  return (
    <View style={{ flex, minHeight, maxHeight: max, borderRadius, borderWidth, borderColor, backgroundColor, overflow: "hidden" }}>
      <View pointerEvents="none" aria-hidden style={{ position: "absolute", top: 0, left: 0, right: 0 }}>
        <Text ref={behind} style={words}>
          {parts.map((p, i) => (p.kind === "plain" ? p.text : <Text key={i} style={{ color: green }}>{p.text}</Text>))}
          {/* A last empty line the box has but plain text drops. */}
          {value.endsWith("\n") ? "\u200b" : ""}
        </Text>
      </View>
      <TextInput ref={field} {...props} value={value}
        onScroll={(e) => {
          const el = behind.current as unknown as HTMLElement | null;
          if (el) el.style.transform = `translateY(-${(e.nativeEvent as unknown as { contentOffset?: { y: number } }).contentOffset?.y ?? 0}px)`;
        }}
        // No scrollbar, so the words wrap at the same width as the green copy behind them.
        style={[words, { minHeight: Number(minHeight ?? 0) - edge, maxHeight: max - edge, color: "transparent", caretColor: box.color, outlineStyle: "none", scrollbarWidth: "none" } as unknown as TextStyle]} />
    </View>
  );
}
