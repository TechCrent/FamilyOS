import { Platform, Text } from "react-native";
import { CalendarPlus } from "lucide-react-native";
import * as IntentLauncher from "expo-intent-launcher";
import { insertExtras, type PhoneEvent } from "@/lib/calendarLinks";
import { FONT } from "./fonts";
import { Tap } from "./Motion";
import { useTheme } from "./theme";
import { useToast } from "./ui";

/** One event into the phone's own calendar app (Android's "add event" screen, filled in). A copy: it isn't kept in step. */
export function AddToPhoneCalendar({ event }: { event: PhoneEvent }) {
  const { colors } = useTheme();
  const toast = useToast();
  if (Platform.OS !== "android") return null;

  async function add() {
    try {
      await IntentLauncher.startActivityAsync("android.intent.action.INSERT", { data: "content://com.android.calendar/events", extra: insertExtras(event) });
    } catch {
      toast("No calendar app on this phone could open it.");
    }
  }

  return (
    <Tap accessibilityRole="button" accessibilityLabel="Add to my phone's calendar" onPress={() => void add()}
      style={{ flexDirection: "row", alignSelf: "flex-start", alignItems: "center", gap: 8, minHeight: 44, paddingHorizontal: 18, borderRadius: 22, marginTop: 12, backgroundColor: colors["surface-2"] }}>
      <CalendarPlus size={16} color={colors.accent} />
      <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 14 }}>Add to my phone's calendar</Text>
    </Tap>
  );
}
