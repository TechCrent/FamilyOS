import { View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { Sun } from "lucide-react-native";
import { Body, Empty, ErrorNote, Meta, Rows, Row, Screen, SectionHead, Skeleton } from "@/design/ui";
import { briefingLine, type Briefing, type BriefingSummary } from "@/lib/assistant";
import { formatDate } from "@/lib/format";
import { openRow } from "@/lib/navigation";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

/** FamilyAI's daily briefing (stage 6). Each record opens its own screen, which checks access again. */
export default function AssistantBriefingScreen() {
  const { id } = useLocalSearchParams<{ id?: string }>();
  const data = useApi<{ briefing: Briefing | null }>(id ? `/assistant/briefing/?id=${encodeURIComponent(id)}` : "/assistant/briefing/");
  const past = useApi<{ briefings: BriefingSummary[] }>("/assistant/briefing/?all=1");
  useRefocus(() => void Promise.all([data.reload(), past.reload()]));
  const b = data.data?.briefing;
  const others = (past.data?.briefings || []).filter((x) => x.id !== b?.id);

  return (
    <Screen back title="Briefing" onRefresh={() => void Promise.all([data.reload(), past.reload()])} refreshing={data.loading}
      lead={b ? formatDate(b.on, { weekday: true }) : undefined}>
      {data.loading && !data.data ? <Skeleton rows={4} /> : data.error ? <ErrorNote message={data.error} onRetry={data.reload} /> : b ? (
        <View>
          {b.summary ? <Body>{b.summary}</Body> : null}
          {b.sections.map((s) => (
            <View key={s.key}>
              <SectionHead title={s.title} />
              {s.items.length ? (
                <Rows>
                  {s.items.map((i, n) => (
                    <Row key={`${s.key}-${n}`} title={i.text}
                      onPress={i.id ? () => openRow({ type: i.type, id: i.id }) : undefined} />
                  ))}
                </Rows>
              ) : <Meta>{s.empty}</Meta>}
            </View>
          ))}
          <Meta style={{ marginTop: 16 }}>Anything you can no longer see has been left out.</Meta>
          {others.length ? (
            <>
              <SectionHead title="Other days" aside={others.length} />
              <Rows>
                {others.map((x) => (
                  <Row key={x.id} icon={Sun} title={formatDate(x.on, { weekday: true })} meta={briefingLine(x)} strong={false}
                    onPress={() => router.push({ pathname: "/assistant-briefing", params: { id: x.id } })} />
                ))}
              </Rows>
              <Meta style={{ marginTop: 6 }}>Kept for 30 days.</Meta>
            </>
          ) : null}
        </View>
      ) : <Empty icon={Sun}>No briefing yet. Turn it on in Assistant.</Empty>}
    </Screen>
  );
}
