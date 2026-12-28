import { Text } from "react-native";
import { type Href, router, Tabs } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Ellipsis, House, Landmark, ListTodo, MessageSquare, type LucideProps } from "lucide-react-native";
import type { ComponentType } from "react";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { ON_WEB } from "@/lib/onWeb";
import { TabPill } from "@/design/Motion";
import { TourTarget } from "@/design/Tour";

/**
 * The five everyday places, icons named as in the console. Everything else opens from More.
 * Tasks and Finance are areas: they open with their own
 * bottom bar and a back arrow, so the main bar is hidden there. Back returns to Home.
 */
const TABS: { name: string; title: string; icon: ComponentType<LucideProps>; area?: boolean }[] = [
  { name: "home", title: "Home", icon: House },
  { name: "tasks", title: "Tasks", icon: ListTodo, area: true },
  { name: "messages", title: "Messages", icon: MessageSquare },
  { name: "finance", title: "Finance", icon: Landmark, area: true },
  { name: "more", title: "More", icon: Ellipsis },
];

export default function TabsLayout() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <Tabs
      // Back from an area (Tasks, Finance) returns to Home.
      backBehavior="firstRoute"
      screenOptions={{
        headerShown: false,
        // A wide browser window would put the name beside the icon, under the pill.
        ...(ON_WEB ? { tabBarLabelPosition: "below-icon" as const } : {}),
        tabBarActiveTintColor: colors.text,
        tabBarInactiveTintColor: colors["text-muted"],
        tabBarStyle: {
          // A floating bar with its own rounded edge.
          backgroundColor: colors.surface,
          borderWidth: 1,
          borderTopWidth: 1,
          borderColor: colors.border,
          borderTopColor: colors.border,
          borderRadius: 28,
          marginHorizontal: 12,
          marginBottom: 8 + insets.bottom,
          height: 72,
          paddingTop: 8,
          paddingBottom: 8,
          elevation: 0,
        },
        tabBarLabelStyle: { fontFamily: FONT.strong, fontSize: 12, marginTop: 2 },
        sceneStyle: { backgroundColor: colors.bg },
      }}
    >
      {TABS.map((tab) => (
        <Tabs.Screen
          key={tab.name}
          name={tab.name}
          options={{
            title: tab.title,
            tabBarAccessibilityLabel: tab.title,
            // Short labels in a fixed bar: grow with the phone's text size up to 130%, then the icon and
            // the spoken name carry it (Batch 13.1).
            tabBarLabel: ({ color }) => (
              <Text maxFontSizeMultiplier={1.15} numberOfLines={1} adjustsFontSizeToFit minimumFontScale={0.8} style={{ color, fontFamily: FONT.strong, fontSize: 12, marginTop: 2 }}>{tab.title}</Text>
            ),
            ...(tab.area ? { tabBarStyle: { display: "none" as const } } : {}),
            // Material-style pill behind the active tab's icon, in a green tint.
            tabBarIcon: ({ color, focused }) => (
              <TourTarget id={`tab.${tab.name}`} bar grow={{ bottom: 20 }} press={() => router.navigate(`/${tab.name}` as Href)}>
                <TabPill on={focused}>
                  <tab.icon size={22} color={focused ? colors["accent-text"] : color} strokeWidth={focused ? 2.1 : 1.75} />
                </TabPill>
              </TourTarget>
            ),
          }}
        />
      ))}
    </Tabs>
  );
}
