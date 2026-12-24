import { View } from "react-native";
import { useTheme } from "@/design/theme";
import { Body, ErrorNote, Group, GroupItem, LinkButton, Meta, Screen, SectionHead, Skeleton, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import type { MyUsage } from "@/lib/assistant";
import { formatDate, formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

/** Settings, "Usage": how much of this person's own share is used, and when it refreshes. Never money. */
export default function UsagePage() {
  const data = useApi<MyUsage>("/assistant/usage/me/");
  const { call } = useSession();
  const toast = useToast();
  const d = data.data;

  async function remove(id: string) {
    try {
      await call(`/assistant/usage/later/?id=${id}`, { method: "DELETE" });
      await data.reload();
    } catch (err) {
      toast(errorText(err));
    }
  }

  return (
    <Screen back title="Usage" onRefresh={() => void data.reload()} refreshing={data.loading && Boolean(d)}>
      {data.error ? <ErrorNote message={data.error} onRetry={data.reload} /> : !d ? <Skeleton rows={3} /> : (
        <View>
          <Group>
            <Bar title="This month" percent={d.month.used_percent} said={`${d.month.used_percent}% used`}
              note={`Refreshes on ${formatDate(d.month.refreshes)}`} />
            <Bar title="Last 24 hours" percent={Math.min(100, Math.round((d.day.used / d.day.limit) * 100))}
              said={`${d.day.used} of ${d.day.limit} questions`}
              note={d.day.refreshes_at ? `You can ask again from ${formatDateTime(d.day.refreshes_at)}` : undefined} />
          </Group>
          {d.later.length ? (
            <>
              <SectionHead title="Waiting for a refresh" />
              <Group>
                {d.later.map((k) => (
                  <GroupItem key={k.id}>
                    <Body>{k.question}</Body>
                    <Meta>{formatDateTime(k.remind_at)}</Meta>
                    <LinkButton label="Remove" onPress={() => void remove(k.id)} />
                  </GroupItem>
                ))}
              </Group>
            </>
          ) : null}
        </View>
      )}
    </Screen>
  );
}

function Bar({ title, percent, said, note }: { title: string; percent: number; said: string; note?: string }) {
  const { colors } = useTheme();
  return (
    <GroupItem>
      <View accessible accessibilityLabel={[title, said, note].filter(Boolean).join(". ")} style={{ gap: 8 }}>
        <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 12 }}>
          <Body>{title}</Body>
          <Meta>{said}</Meta>
        </View>
        <View style={{ height: 8, borderRadius: 4, backgroundColor: colors.border, overflow: "hidden" }}>
          <View style={{ width: `${percent}%`, height: 8, borderRadius: 4, backgroundColor: colors.accent }} />
        </View>
        {note ? <Meta>{note}</Meta> : null}
      </View>
    </GroupItem>
  );
}
