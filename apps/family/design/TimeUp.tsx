import { View } from "react-native";
import { useSession } from "@/lib/session";
import { useTheme } from "@/design/theme";
import { Body, Mark, SecondaryButton, Title } from "@/design/ui";

/** Web version only: today's time is used up, for someone who also has the Android app (ADR 0007). */
export function TimeUp() {
  const { colors } = useTheme();
  const { signOut } = useSession();
  return (
    <View accessibilityLiveRegion="polite" style={{ flex: 1, justifyContent: "center", alignItems: "center", padding: 24, backgroundColor: colors.bg }}>
      <View style={{ width: "100%", maxWidth: 420, gap: 14 }}>
        <Mark size={56} />
        <Title>That's today's time on the web</Title>
        <Body tone="secondary">Carry on in the app on your phone. The web opens again for you tomorrow.</Body>
        <SecondaryButton label="Sign out" onPress={() => void signOut()} />
      </View>
    </View>
  );
}
