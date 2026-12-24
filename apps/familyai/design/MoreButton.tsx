import { Text } from "react-native";
import { Press } from "./anim";
import { FONT } from "./fonts";
import { useTheme } from "./theme";

/** Under an answer that summarised more: asks for the detailed breakdown. */
export function MoreButton({ onPress }: { onPress: () => void }) {
  const { colors } = useTheme();
  return (
    <Press scale={0.95} accessibilityRole="button" accessibilityHint="Gives the detailed breakdown" onPress={onPress}
      style={({ pressed }) => ({
        minHeight: 44, justifyContent: "center", paddingHorizontal: 20, borderRadius: 22, borderWidth: 1,
        borderColor: colors.border, backgroundColor: pressed ? colors["surface-2"] : "transparent",
      })}>
      <Text style={{ color: colors.accent, fontFamily: FONT.strong, fontSize: 16 }}>Tell me more</Text>
    </Press>
  );
}
