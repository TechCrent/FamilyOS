import { View } from "react-native";
import { router } from "expo-router";
import { Bell, Briefcase, Landmark } from "lucide-react-native";
import { ErrorNote, Hero, Meta, Row, Rows, Screen, SectionHead, Skeleton, Title } from "@/design/ui";
import { ProfilePhoto } from "@/design/ProfilePhoto";
import { firstName, type MyProfile } from "@/lib/circle";
import { formatDate } from "@/lib/format";
import type { Fund, Mine } from "@/lib/money";
import { useApi } from "@/lib/useApi";
import { useUnread } from "@/lib/unread";
import { useRefocus } from "@/lib/useRefocus";

type Business = { id: string; name: string };

function greeting(now = new Date()) {
  const h = now.getHours();
  // The same rule as the family app: evening from 18:00.
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

/** Home: a greeting, what's waiting, and what's been shared with you. */
export default function HomeScreen() {
  const me = useApi<MyProfile>("/circle/me/");
  const businesses = useApi<Business[]>("/businesses/");
  const funds = useApi<Fund[]>("/finance/entities/");
  const mine = useApi<Mine>("/finance/me/");
  const due = (mine.data?.dues || []).filter((d) => !d.notice);
  const unread = useUnread();
  const name = me.data ? firstName(me.data.name) : "";
  // Coming back to Home picks up anything shared or taken back meanwhile.
  const refreshUnread = unread.refresh;
  // ...and coming back to the app does too.
  useRefocus(() => { void businesses.reload(); void funds.reload(); void mine.reload(); refreshUnread(); });
  const sharedText = (load: { data?: { name: string }[]; error: string | null }) =>
    load.data?.length ? load.data.slice(0, 3).map((b) => b.name).join(", ") : load.error ? "Couldn't load. Pull down to try again." : "Nothing shared yet";

  return (
    <Screen
      header={
        <View style={{ flexDirection: "row", alignItems: "center", gap: 14, paddingTop: 12, paddingBottom: 8 }}>
          <ProfilePhoto profile={me.data} size={48} />
          <View style={{ flexShrink: 1 }}>
            <Meta>{formatDate(new Date(), { weekday: true })}</Meta>
            <Title size={25}>{name ? `${greeting()}, ${name}` : greeting()}</Title>
          </View>
        </View>
      }
      onRefresh={() => { void me.refresh(); void businesses.refresh(); void funds.refresh(); void mine.refresh(); unread.refresh(); }}
      refreshing={me.refreshing}
    >
      {me.error ? <ErrorNote message={me.error} onRetry={me.refresh} /> : null}

      {due.length ? (
        <View style={{ marginTop: 6, marginBottom: 10 }}>
          <Hero
            overline="Waiting for you"
            title={`${due.length} due payment${due.length === 1 ? "" : "s"}${due.some((d) => d.overdue) ? ", overdue" : ""}`}
            detail={[...new Set(due.map((d) => d.fund))].slice(0, 3).join(", ")}
            button="Open"
            // All in one fund: open that fund; several funds: the Shared list.
            onPress={() => {
              const ids = new Set(due.map((d) => d.entity_id));
              const only = due[0].entity_id;
              router.navigate(ids.size === 1 && only ? `/fund/${only}` : "/shared");
            }}
          />
        </View>
      ) : <SectionHead title="Waiting for you" />}
      <Rows>
        <Row
          icon={Bell}
          title={unread.count ? `${unread.count} unread notification${unread.count === 1 ? "" : "s"}` : "Nothing unread"}
          meta={unread.count ? "Tap to read them" : "You're up to date"}
          badge={unread.count || null}
          onPress={() => router.navigate("/notifications")}
        />
      </Rows>

      <SectionHead title="Shared with you" action={{ label: "See all", onPress: () => router.navigate("/shared") }} />
      {/* Both lists, so Funds never says "Nothing shared yet" while it is still loading. */}
      {businesses.loading || funds.loading ? <Skeleton rows={1} /> : (
        <Rows>
          <Row
            icon={Briefcase}
            title="Businesses"
            meta={sharedText(businesses)} metaDanger={!businesses.data?.length && !!businesses.error}
            aside={businesses.data?.length ? String(businesses.data.length) : null}
            onPress={() => router.navigate("/shared")}
          />
          <Row
            icon={Landmark}
            title="Funds"
            meta={sharedText(funds)} metaDanger={!funds.data?.length && !!funds.error}
            aside={funds.data?.length ? String(funds.data.length) : null}
            onPress={() => router.navigate("/shared")}
          />
        </Rows>
      )}

    </Screen>
  );
}
