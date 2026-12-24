import { useEffect, useState } from "react";
import { Image, Linking, Modal, Pressable, ScrollView, Text, View } from "react-native";
import { X } from "lucide-react-native";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import type { AnswerPicture } from "@/lib/assistant";
import { useSession } from "@/lib/session";
import { IconButton, LinkButton, Meta } from "./ui";

const SIZE = 132;

/** Pictures it found, under the answer (stage 10). They come through the family's server, so no outside site sees
 * this phone; a tap shows one large, with who made it and a way to its page. */
export function Pictures({ conversation, pictures }: { conversation: string; pictures: AnswerPicture[] }) {
  const [big, setBig] = useState<AnswerPicture | null>(null);
  if (!pictures.length) return null;
  return (
    <>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginHorizontal: -4 }} contentContainerStyle={{ gap: 8, paddingHorizontal: 4 }}>
        {pictures.map((p) => (
          <Pressable key={p.id} accessibilityRole="imagebutton" accessibilityLabel={p.title} onPress={() => setBig(p)}>
            <Picture conversation={conversation} picture={p} style={{ width: SIZE, height: SIZE, borderRadius: 14 }} />
          </Pressable>
        ))}
      </ScrollView>
      <Modal visible={Boolean(big)} transparent animationType="fade" onRequestClose={() => setBig(null)}>
        {big ? <Enlarged conversation={conversation} picture={big} onClose={() => setBig(null)} /> : null}
      </Modal>
    </>
  );
}

function Enlarged({ conversation, picture, onClose }: { conversation: string; picture: AnswerPicture; onClose: () => void }) {
  const { colors } = useTheme();
  return (
    <Pressable onPress={onClose} style={{ flex: 1, backgroundColor: "rgba(0,0,0,0.96)", justifyContent: "center", padding: 20 }}>
      <View style={{ position: "absolute", top: 36, right: 12 }}><IconButton icon={X} label="Close" onPress={onClose} /></View>
      <Picture conversation={conversation} picture={picture} style={{ width: "100%", aspectRatio: 1, borderRadius: 16 }} contain />
      <Text style={{ color: "#fff", fontFamily: FONT.strong, fontSize: 16, marginTop: 14 }}>{picture.title}</Text>
      {picture.credit ? <Meta style={{ color: colors["text-secondary"], marginTop: 4 }}>{picture.credit}</Meta> : null}
      <View style={{ alignItems: "flex-start", marginTop: 6 }}>
        <LinkButton label={`Open ${picture.site}`} onPress={() => void Linking.openURL(picture.url).catch(() => undefined)} />
      </View>
    </Pressable>
  );
}

function Picture({ conversation, picture, style, contain }: { conversation: string; picture: AnswerPicture; style: object; contain?: boolean }) {
  const { picture: load } = useSession();
  const { colors } = useTheme();
  const [uri, setUri] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    load(`/assistant/conversations/${conversation}/pictures/${picture.id}/`).then((u) => { if (live) setUri(u); }).catch(() => undefined);
    return () => { live = false; };
  }, [conversation, picture.id, load]);
  return uri
    ? <Image source={{ uri }} style={style} resizeMode={contain ? "contain" : "cover"} accessibilityIgnoresInvertColors />
    : <View style={[style, { backgroundColor: colors.border }]} />;
}
