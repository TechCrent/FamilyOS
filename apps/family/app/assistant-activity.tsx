import { View } from "react-native";
import { History } from "lucide-react-native";
import { ActionCardView } from "@/design/ActionCardView";
import { TaskCardView } from "@/design/TaskCardView";
import { Empty, ErrorNote, LinkButton, Meta, Screen, Skeleton, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import type { ActivityItem } from "@/lib/assistant";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

/** What FamilyAI did for you (stage 4): tasks and single cards, newest first. Only you see it; it's kept as long
 * as the conversation it came from (30 days after the last question), and you can remove any of it. */
export default function AssistantActivity() {
  const items = useApi<ActivityItem[]>("/assistant/activity/");
  useRefocus(() => void items.reload());
  const { call } = useSession();
  const toast = useToast();

  async function removeAction(id: string) {
    try {
      await call(`/assistant/activity/actions/${id}/`, { method: "DELETE" });
      void items.reload();
    } catch (err) {
      toast(errorText(err, "That didn't work. Try again."));
    }
  }

  return (
    <Screen back title="FamilyAI activity" onRefresh={items.reload} refreshing={items.loading}
      lead="Only you see this.">
      {items.loading && !items.data ? <Skeleton rows={3} /> : items.error ? <ErrorNote message={items.error} onRetry={items.reload} /> : items.data?.length ? (
        <View style={{ marginTop: 12, gap: 12 }}>
          {items.data.map((i) => i.type === "task" ? (
            <TaskCardView key={i.task.id} task={i.task} onChange={() => void items.reload()} onRemove={() => void items.reload()} />
          ) : (
            <View key={i.action.id}>
              <ActionCardView card={i.action} onChange={() => void items.reload()} />
              {i.action.status !== "waiting" ? (
                <LinkButton label="Remove from history" danger onPress={() => void removeAction(i.action.id)} />
              ) : null}
            </View>
          ))}
          <Meta>Kept 30 days after the conversation's last question.</Meta>
        </View>
      ) : <Empty icon={History}>Nothing yet.</Empty>}
    </Screen>
  );
}
