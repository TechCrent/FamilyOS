import { View } from "react-native";
import { BRAND } from "./ui";
import { useTheme } from "./theme";

/** Added to the tree by one person and waiting for another to confirm them. Sits on the corner of their card. */
export function WaitingDot({ corner = true, size = 12 }: { corner?: boolean; size?: number }) {
  const { colors } = useTheme();
  return (
    <View
      pointerEvents="none"
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
      style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: BRAND, borderWidth: 2, borderColor: colors.bg, ...(corner ? { position: "absolute" as const, top: -4, right: -4 } : null) }}
    />
  );
}
