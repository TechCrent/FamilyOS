import { StyleSheet, View } from "react-native";
import { StatusBar } from "expo-status-bar";
import { useTheme } from "@/design/theme";
import { Body, Mark, PrimaryButton, Title, useToast } from "@/design/ui";
import { OTHER_APP, openOtherAppInfo } from "@/lib/otherApp";

/** Shown instead of the app while FamilyOS is on this phone. */
export function OtherAppBlock() {
  const { colors } = useTheme();
  const toast = useToast();
  const light = colors.bg !== "#090909";
  return (
    <View style={[styles.page, { backgroundColor: colors.bg }]}>
      <StatusBar style={light ? "dark" : "light"} />
      <Mark size={44} />
      <Title size={24}>{OTHER_APP.name} is on this phone</Title>
      <Body tone="secondary" style={styles.center}>
        Family Circle and {OTHER_APP.name} can't be on the same phone. Uninstall one of them to go on.
      </Body>
      <View style={styles.button}>
        <PrimaryButton label={`Uninstall ${OTHER_APP.name}`} onPress={() => void openOtherAppInfo().catch(() => toast("Open Settings, then Apps, to uninstall it."))} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  page: { flex: 1, alignItems: "center", justifyContent: "center", padding: 28, gap: 14 },
  center: { textAlign: "center" },
  button: { alignSelf: "stretch", marginTop: 8 },
});
