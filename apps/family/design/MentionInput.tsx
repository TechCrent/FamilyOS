import { StyleSheet, Text, TextInput, useWindowDimensions, type TextInputProps, type TextStyle } from "react-native";
import { boxMaxHeight } from "@/lib/boxHeight";
import { mentionParts } from "@/lib/mentions";

export type MentionInputProps = Omit<TextInputProps, "value" | "children"> & {
  value: string;
  /** Usernames that count here, and whether @everyone does. */
  names: string[];
  everyone: boolean;
  green: string;
};

/** A message box that shows @names in green as they're typed: the words are given in parts instead of as one value. The
 *  web app has its own (MentionInput.web.tsx), where a text box can't hold parts.
 *
 *  It grows line by line up to about six lines, then scrolls inside itself. Give it no `flex` in `style`: a flexed box
 *  inside a wrapper has a height of nothing to start from, so it stays at its minimum and never grows. */
export function MentionInput({ value, names, everyone, green, style, ...props }: MentionInputProps) {
  const { height, fontScale } = useWindowDimensions();
  const box = StyleSheet.flatten(style) as TextStyle;
  const maxHeight = boxMaxHeight({
    fontSize: box.fontSize ?? 15, lineHeight: box.lineHeight, fontScale, windowHeight: height,
    padding: Number(box.paddingTop ?? box.paddingVertical ?? 0) + Number(box.paddingBottom ?? box.paddingVertical ?? 0),
  });
  return (
    <TextInput {...props} style={[box, { maxHeight }]}>
      {mentionParts(value, names, everyone, null).map((p, i) => (p.kind === "plain" ? <Text key={i}>{p.text}</Text> : <Text key={i} style={{ color: green }}>{p.text}</Text>))}
    </TextInput>
  );
}
