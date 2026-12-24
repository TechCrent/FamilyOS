import { Text, View } from "react-native";
import { FONT } from "./fonts";
import type { ReactNode } from "react";
import { BRAND, INK } from "./ui";
import { useTheme } from "./theme";
import { ServerImage } from "./ServerImage";

/**
 * A person's photo when they've added one (develop-readiness R3); otherwise their initials in a circle:
 * the brand's black and green for the living, quiet grey for those remembered.
 */
export function Avatar({ letters, size = 40, muted, photoOf, photoVersion }: {
  letters: string; size?: number; muted?: boolean;
  /** The person's id, when they have a photo. */
  photoOf?: string | null;
  /** Changes when the photo changes, so a new one shows straight away. */
  photoVersion?: string | number;
}) {
  const { colors } = useTheme();
  if (photoOf) {
    const path = `/families/people/${photoOf}/photo/${photoVersion ? `?v=${photoVersion}` : ""}`;
    return (
      <View accessibilityElementsHidden importantForAccessibility="no"
        style={{ width: size, height: size, borderRadius: size / 2, overflow: "hidden", borderWidth: 1, borderColor: colors.border }}>
        <ServerImage path={path} style={{ width: size, height: size, opacity: muted ? 0.7 : 1 }} resizeMode="cover" />
      </View>
    );
  }
  return (
    <View
      accessibilityElementsHidden
      importantForAccessibility="no"
      style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: muted ? colors["surface-2"] : INK, alignItems: "center", justifyContent: "center", borderWidth: 1, borderColor: muted ? colors.border : "#3A3A3A" }}
    >
      <Text allowFontScaling={false} style={{ color: muted ? colors["text-muted"] : BRAND, fontFamily: FONT.serif, fontSize: size * 0.38 }}>{letters || "?"}</Text>
    </View>
  );
}

/** A thin green ring around someone with something new to read. */
export function Ringed({ on, children }: { on: boolean; children: ReactNode }) {
  const { colors } = useTheme();
  return <View style={{ borderRadius: 999, borderWidth: 2, padding: 1, borderColor: on ? colors.accent : "transparent" }}>{children}</View>;
}
