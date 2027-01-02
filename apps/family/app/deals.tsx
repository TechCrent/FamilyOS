import { useEffect, useState } from "react";
import { View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { Handshake, Plus } from "lucide-react-native";
import { clearParams } from "@/lib/usedParams";
import { Chips, Empty, ErrorNote, Row, Rows, Screen, Skeleton } from "@/design/ui";
import { LocalPages } from "@/design/PagedList";
import { NewDeal } from "@/design/DealStart";
import { EyeButton, useHiddenAmounts } from "@/design/HiddenAmounts";
import { InfoButton } from "@/design/PlaceParts";
import { dealMeta, STATUS_FILTERS, type DealRow } from "@/lib/deals";
import { formatDate, statusTone } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

/** One-off deals the family or this person is in. Ten a page, filtered by how far they are. */
export default function DealsScreen() {
  const [status, setStatus] = useState<(typeof STATUS_FILTERS)[number]["id"]>("");
  const eye = useHiddenAmounts();
  const [making, setMaking] = useState(false);
  // "Start a deal" elsewhere opens the form here, once.
  const { new: asked } = useLocalSearchParams<{ new?: string }>();
  useEffect(() => {
    if (!asked) return;
    setMaking(true);
    clearParams({ new: undefined });
  }, [asked]);
  const list = useApi<DealRow[]>(status ? `/deals/?status=${status}` : "/deals/");
  useRefocus(() => void list.reload());
  const rows = list.data || [];
  return (
    <Screen back title="Deals" action={{ icon: Plus, label: "Start a deal", onPress: () => setMaking(true) }} onRefresh={list.refresh} refreshing={list.refreshing}>
      <View style={{ flexDirection: "row", justifyContent: "flex-end", alignItems: "center" }}>{(list.data || []).some((d) => !d.amounts_hidden) ? <EyeButton shown={eye.shown} onToggle={eye.toggle} /> : null}<InfoButton infoKey="deal" /></View>
      <Chips label="Which deals" value={status} onChange={setStatus} options={STATUS_FILTERS} />
      <View style={{ height: 12 }} />
      {list.error ? <ErrorNote message={list.error} onRetry={list.refresh} /> : null}
      {list.loading ? <Skeleton rows={3} /> : rows.length ? (
        <LocalPages rows={rows} resetKey={status}>{(page) => (
          <Rows>
            {page.map((d) => (
              <Row key={d.id} icon={Handshake} tour="deal.first" title={d.name} meta={dealMeta(d, formatDate, eye.mask)} status={{ label: d.status_label, tone: statusTone(d.status) }}
                onPress={() => router.push({ pathname: "/deal/[id]", params: { id: d.id } })} />
            ))}
          </Rows>
        )}</LocalPages>
      ) : list.data ? <Empty icon={Handshake}>{status ? "No deals like that." : "No deals yet. Tap + to start one."}</Empty> : null}
      <NewDeal open={making} onClose={() => setMaking(false)} onMade={(d) => router.push({ pathname: "/deal/[id]", params: { id: d.id } })} />
    </Screen>
  );
}
