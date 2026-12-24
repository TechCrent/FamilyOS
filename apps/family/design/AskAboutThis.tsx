import { router } from "expo-router";
import { View } from "react-native";
import { useAssistantStatus } from "@/lib/assistant";
import { LinkButton } from "./ui";

/**
 * "Ask about this" on a record's screen (FamilyAI stage 1.6). Opens Ask with the record as context; the server
 * checks again that the person can see it. Shows only while the assistant can be used.
 */
export function AskAboutThis({ area, type, id }: { area: string; type: string; id: string }) {
  const status = useAssistantStatus();
  if (!status.data?.available) return null;
  return (
    <View style={{ marginTop: 8, alignSelf: "flex-start" }}>
      <LinkButton label="Ask about this"
        onPress={() => router.push({ pathname: "/assistant", params: { area, about_type: type, about_id: id } })} />
    </View>
  );
}
