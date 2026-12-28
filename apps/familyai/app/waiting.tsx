import { View } from "react-native";
import { Hourglass } from "lucide-react-native";
import { ActionCardView } from "@/design/ActionCardView";
import { Empty, ErrorNote, Meta, Screen, Skeleton } from "@/design/ui";
import type { ActionCard } from "@/lib/assistant";
import { useApi } from "@/lib/useApi";

/** Cards not yet decided (stage 3). */
export default function Waiting() {
  const cards = useApi<ActionCard[]>("/assistant/actions/");
  return (
    <Screen back title="Waiting for you" onRefresh={cards.reload} refreshing={cards.loading}>
      {cards.loading && !cards.data ? <Skeleton rows={2} /> : cards.error ? <ErrorNote message={cards.error} onRetry={cards.reload} /> : cards.data?.length ? (
        <>
          <View style={{ marginTop: 12, gap: 10 }}>
            {cards.data.map((c) => <ActionCardView key={c.id} card={c} onChange={() => void cards.reload()} />)}
          </View>
          <Meta style={{ marginTop: 8 }}>Nothing happens unless you tap Confirm. Cards expire after 10 minutes, or 30 in a plan.</Meta>
        </>
      ) : <Empty icon={Hourglass}>Nothing is waiting for you.</Empty>}
    </Screen>
  );
}
