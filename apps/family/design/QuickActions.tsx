import { Text, View } from "react-native";
import { type Href, router } from "expo-router";
import { BookOpen, CalendarPlus, FilePlus2, HandCoins, ListChecks, ListPlus, UserPlus } from "lucide-react-native";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { Tap } from "./Motion";
import { greenText, SectionHead } from "./ui";

/** The common actions (Batch 8.1). Each opens its area's own form, with that area's own rules: there are no
 * second versions of forms here. The same list is in search, which doubles as the command palette. */
export const QUICK_ACTIONS: { label: string; words: string; icon: typeof ListPlus; href: Href }[] = [
  { label: "New task", words: "new task to do", icon: ListPlus, href: "/tasks?new=1" },
  { label: "New event", words: "new event calendar", icon: CalendarPlus, href: "/calendar?new=1" },
  { label: "Ask for money", words: "ask money fund request", icon: HandCoins, href: "/finance?ask=1" },
  { label: "Add a document", words: "add upload document file", icon: FilePlus2, href: "/documents?new=1" },
  { label: "Add a contact", words: "add contact person", icon: UserPlus, href: "/contacts?new=1" },
  { label: "Tell a story", words: "tell story family history memory", icon: BookOpen, href: "/history?tell=1" },
  { label: "Start a workflow", words: "start workflow checklist", icon: ListChecks, href: "/workflows" },
];

export function QuickActions() {
  const { colors } = useTheme();
  return (
    <>
      <SectionHead title="Quick actions" />
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 10 }}>
        {QUICK_ACTIONS.map((a) => (
          <Tap key={a.label} accessibilityRole="button" accessibilityLabel={a.label} onPress={() => router.push(a.href)}
            style={{ flexDirection: "row", alignItems: "center", gap: 8, minHeight: 48, paddingHorizontal: 16, borderRadius: 24,
              borderWidth: 1, borderColor: colors.bg === "#090909" ? colors.surface : colors.border, backgroundColor: colors.surface }}>
            <a.icon size={18} color={greenText(colors)} strokeWidth={1.75} />
            <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 13 }}>{a.label}</Text>
          </Tap>
        ))}
      </View>
    </>
  );
}
