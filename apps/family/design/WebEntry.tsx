import type { ReactNode } from "react";
import { ScrollView, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { Mark } from "@/design/ui";

/** The page around signing in and unlocking in a browser: one narrow column, on a phone or a wide screen. */
export function WebEntry({ children }: { children: ReactNode }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <ScrollView keyboardShouldPersistTaps="handled" style={{ backgroundColor: colors.bg }} contentContainerStyle={{ flexGrow: 1, alignItems: "center", paddingHorizontal: 20, paddingTop: insets.top + 40, paddingBottom: insets.bottom + 40 }}>
      <View style={{ width: "100%", maxWidth: 420, gap: 16 }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 14, marginBottom: 16 }}>
          <Mark size={56} />
          <Text style={{ color: colors.text, fontFamily: FONT.serif, fontSize: 20 }}>FamilyOS</Text>
        </View>
        {children}
      </View>
    </ScrollView>
  );
}
