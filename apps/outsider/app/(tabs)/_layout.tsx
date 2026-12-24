import { useEffect, type ComponentType } from "react";
import { AppState } from "react-native";
import { type Href, router, Tabs } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Bell, CircleUser, FolderOpen, House, MessageSquare, type LucideProps } from "lucide-react-native";
import { useTheme } from "@/design/theme";
import { FONT } from "@/design/fonts";
import { TabPill } from "@/design/Motion";
import { TourTarget } from "@/design/Tour";
import { useUnread } from "@/lib/unread";
import type { MyProfile } from "@/lib/circle";
import { useApi } from "@/lib/useApi";

/** Family Circle's four places, laid out like the family app's bottom bar. */
const TABS: { name: string; title: string; icon: ComponentType<LucideProps> }[] = [
  { name: "home", title: "Home", icon: House },
  { name: "shared", title: "Shared", icon: FolderOpen },
  { name: "messages", title: "Messages", icon: MessageSquare },
  { name: "notifications", title: "Inbox", icon: Bell },
  { name: "me", title: "Me", icon: CircleUser },
];

export default function TabsLayout() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { count } = useUnread();
  // Messages appears only while it's on for them.
  const me = useApi<MyProfile>("/circle/me/");
  const messages = Boolean(me.data?.messages);
  // Messages can be turned on or off by the family at any time: check again when the app comes back,
  // and quietly every half minute while it's open, so the tab goes or appears without a restart.
  const refreshMe = me.refresh;
  const reloadMe = me.reload;
  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "active") void refreshMe();
    });
    const timer = setInterval(() => {
      if (AppState.currentState === "active") void reloadMe();
    }, 30000);
    return () => {
      sub.remove();
      clearInterval(timer);
    };
  }, [refreshMe, reloadMe]);
  return (
    <Tabs
      backBehavior="firstRoute"
      screenOptions={{
        headerShown: false,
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
            ...(tab.name === "messages" && !messages ? { href: null } : {}),
            tabBarAccessibilityLabel: tab.name === "notifications" && count ? `Notifications, ${count} unread` : tab.title,
            tabBarBadge: tab.name === "notifications" && count ? (count > 99 ? "99+" : count) : undefined,
            tabBarBadgeStyle: { backgroundColor: colors.accent, color: "#111111", fontFamily: FONT.strong, fontSize: 11 },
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
