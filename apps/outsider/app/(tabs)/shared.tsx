import { router } from "expo-router";
import { useRefocus } from "@/lib/useRefocus";
import { Briefcase, FolderOpen, Landmark } from "lucide-react-native";
import { Empty, ErrorNote, Row, Rows, Screen, SectionHead, Skeleton } from "@/design/ui";
import { accessLabel, type Fund } from "@/lib/money";
import { useApi } from "@/lib/useApi";

type Business = { id: string; public_id?: string; name: string; industry?: string; status_label?: string; my_access?: string[] };

/** What's been shared with you, grouped by kind. */
export default function SharedScreen() {
  const businesses = useApi<Business[]>("/businesses/");
  const funds = useApi<Fund[]>("/finance/entities/");
  // A share taken back by the family goes from here as soon as the tab is opened again.
  const reloadBusinesses = businesses.reload;
  const reloadFunds = funds.reload;
  // Also when the app comes back to the front.
  useRefocus(() => {
    void reloadBusinesses();
    void reloadFunds();
  });
  const rows = businesses.data || [];
  const fundRows = funds.data || [];
  return (
    <Screen title="Shared" onRefresh={() => { void businesses.refresh(); void funds.refresh(); }} refreshing={businesses.refreshing}>
      <SectionHead title="Businesses" aside={rows.length || undefined} />
      {businesses.loading ? <Skeleton rows={2} /> : businesses.error ? <ErrorNote message={businesses.error} onRetry={businesses.refresh} /> : rows.length ? (
        <Rows>
          {rows.map((b) => (
            <Row key={b.id} icon={Briefcase} title={b.name} meta={b.industry || null} onPress={() => router.push(`/business/${b.id}`)} />
          ))}
        </Rows>
      ) : (
        <Empty icon={FolderOpen}>Nothing here yet.</Empty>
      )}

      <SectionHead title="Funds" aside={fundRows.length || undefined} />
      {funds.loading ? <Skeleton rows={1} /> : funds.error ? <ErrorNote message={funds.error} onRetry={funds.refresh} /> : fundRows.length ? (
        <Rows>
          {fundRows.map((f) => (
            <Row key={f.id} icon={Landmark} title={f.name} meta={accessLabel(f.access)} onPress={() => router.push(`/fund/${f.id}`)} />
          ))}
        </Rows>
      ) : (
        <Empty icon={Landmark}>Nothing here yet.</Empty>
      )}
    </Screen>
  );
}
