import { useEffect, useMemo, useState } from "react";
import { View } from "react-native";
import { Activity } from "lucide-react-native";
import { Chips, Empty, ErrorNote, LinkButton, Meta, Row, Rows, Screen, Skeleton, TextField } from "@/design/ui";
import { LocalPages } from "@/design/PagedList";
import { DEPARTMENTS, departmentIcon } from "@/design/departments";
import { formatRelative } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { useApi } from "@/lib/useApi";
import { correctionStatus, linkedId, type ActivityItem } from "@/lib/activity";
import { useRefocus } from "@/lib/useRefocus";

const AREAS = [{ id: "", label: "Every area" }, ...Object.entries(DEPARTMENTS).map(([id, d]) => ({ id, label: d.label }))];

/**
 * Everything that happened in the family that you may see (Batch 15, G5), searchable by words. A change or a
 * withdrawal never edits the original: both stay, tagged, and tapping either shows the two together.
 */
export default function ActivityScreen() {
  const { nameOf } = useMemberNames();
  const [typed, setTyped] = useState("");
  const [words, setWords] = useState("");
  const [area, setArea] = useState("");
  const [pair, setPair] = useState<string[] | null>(null);

  // Search once typing pauses.
  useEffect(() => {
    const t = setTimeout(() => setWords(typed.trim()), 350);
    return () => clearTimeout(t);
  }, [typed]);

  const path = `/activity/feed/?limit=200${words ? `&q=${encodeURIComponent(words)}` : ""}${area ? `&department=${area}` : ""}`;
  const feed = useApi<ActivityItem[]>(path);
  useRefocus(() => void feed.reload());
  const rows = useMemo(() => {
    const all = feed.data || [];
    return pair ? all.filter((r) => pair.includes(r.id)) : all;
  }, [feed.data, pair]);

  return (
    <Screen back bell={false} title="Activity" onRefresh={feed.refresh} refreshing={feed.refreshing}>
      {pair ? (
        <View style={{ flexDirection: "row", alignItems: "center", gap: 12, marginTop: 12 }}>
          <View style={{ flex: 1 }}><Meta>The original and its change</Meta></View>
          <LinkButton label="All activity" onPress={() => setPair(null)} />
        </View>
      ) : (
        <View style={{ marginTop: 12, marginBottom: 8, gap: 8 }}>
          <TextField label="Search activity" value={typed} onChangeText={setTyped} placeholder="Words in what happened" returnKeyType="search" />
          <Chips sections label="Area" value={area} options={AREAS} onChange={setArea} />
        </View>
      )}
      {feed.loading && !feed.data ? <Skeleton rows={4} /> : feed.error ? <ErrorNote message={feed.error} onRetry={feed.refresh} /> : rows.length ? (
        <LocalPages keepScroll rows={rows} resetKey={path + (pair || []).join()}>{(page) => (
          <Rows>
            {page.map((item) => {
              const other = linkedId(item);
              return (
                <Row
                  key={item.id}
                  icon={departmentIcon(item.department)}
                  strong={false}
                  title={item.summary || item.title}
                  meta={[nameOf(item.actor || item.actor_username), formatRelative(item.occurred_at)].filter(Boolean).join(" · ")}
                  status={correctionStatus(item)}
                  onPress={other && !pair ? () => setPair([item.id, other]) : undefined}
                />
              );
            })}
          </Rows>
        )}</LocalPages>
      ) : <Empty icon={Activity}>{words ? `Nothing matches "${words}".` : "No activity yet."}</Empty>}
    </Screen>
  );
}
