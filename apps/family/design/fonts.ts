import { Fraunces_400Regular } from "@expo-google-fonts/fraunces/400Regular";
import { Fraunces_600SemiBold } from "@expo-google-fonts/fraunces/600SemiBold";
import { SourceSans3_400Regular } from "@expo-google-fonts/source-sans-3/400Regular";
import { SourceSans3_600SemiBold } from "@expo-google-fonts/source-sans-3/600SemiBold";
import { SourceSans3_700Bold } from "@expo-google-fonts/source-sans-3/700Bold";

/** The console's type, bundled with the app: Fraunces for titles, Source Sans 3 for everything else. */
export const FONT_FILES = {
  Fraunces_400Regular,
  Fraunces_600SemiBold,
  SourceSans3_400Regular,
  SourceSans3_600SemiBold,
  SourceSans3_700Bold,
};

/**
 * Each weight is its own family on Android, so styles pick a family here
 * instead of setting fontWeight.
 */
export const FONT = {
  serif: "Fraunces_600SemiBold",
  serifRegular: "Fraunces_400Regular",
  body: "SourceSans3_400Regular",
  strong: "SourceSans3_600SemiBold",
  bold: "SourceSans3_700Bold",
} as const;
