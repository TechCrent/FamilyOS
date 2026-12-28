import { Linking, Text } from "react-native";
import { linkParts } from "@/lib/mentions";

/** A message's words, with each web address as a short link that opens it. Goes inside a Text. */
export function Linked({ text }: { text: string }) {
  return (
    <>
      {linkParts(text).map((p, i) => (p.url ? (
        <Text key={i} accessibilityRole="link" style={{ textDecorationLine: "underline" }} onPress={() => void Linking.openURL(p.url!).catch(() => undefined)}>{p.text}</Text>
      ) : p.text))}
    </>
  );
}
