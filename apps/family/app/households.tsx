import { router } from "expo-router";
import { House } from "lucide-react-native";
import { Empty, ErrorNote, Meta, Row, Rows, Screen, Skeleton } from "@/design/ui";
import { LocalPages } from "@/design/PagedList";
import { labelFor } from "@/lib/format";
import { standing, type HouseholdSummary } from "@/lib/households";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

/** D17: the households this person belongs to. Living somewhere gives access to shared household information only. */
export default function HouseholdsScreen() {
  const list = useApi<{ can_create: boolean; households: HouseholdSummary[] }>("/households/");
  useRefocus(() => void list.reload());
  const rows = list.data?.households || [];

  return (
    <Screen back title="Households" onRefresh={list.refresh} refreshing={list.refreshing}>
      {list.error ? <ErrorNote message={list.error} onRetry={list.refresh} /> : null}
      {list.loading ? (
        <Skeleton rows={2} />
      ) : rows.length ? (
        <LocalPages rows={rows}>{(page) => (
        <Rows>
          {page.map((h) => (
            <Row
              key={h.id}
              icon={House}
              tour="household.first" title={h.name}
              meta={[labelFor(h.category), h.location || null].filter(Boolean).join(" · ")}
              status={{ label: standing(h), tone: "neutral" }}
              onPress={() => router.push({ pathname: "/household/[id]", params: { id: h.id } })}
            />
          ))}
        </Rows>
        )}</LocalPages>
      ) : list.data ? (
        <Empty icon={House}>You aren't part of any household yet.</Empty>
      ) : null}
    </Screen>
  );
}
