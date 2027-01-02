import { View } from "react-native";
import { router } from "expo-router";
import { ListTodo } from "lucide-react-native";
import { Row, Rows, SectionHead } from "@/design/ui";
import { PagedList } from "@/design/PagedList";
import { taskStatus } from "@/design/HomeExtras";
import { useTheme } from "@/design/theme";
import { formatDueAt } from "@/lib/format";
import { anyOf, doers, STATUS_GROUPS, type Task } from "@/lib/tasks";
import { usePaged } from "@/lib/usePaged";
import { useRefocus } from "@/lib/useRefocus";

/** The household's open tasks: the same ones as in Tasks. */
export function HouseholdTasks({ householdId, nameOf, canAdd }: { householdId: string; nameOf: (username: string) => string; canAdd: boolean }) {
  const { colors } = useTheme();
  const list = usePaged<Task>(`/tasks/?household=${householdId}&status=${STATUS_GROUPS.open}`);
  useRefocus(() => void list.reload());
  return (
    <View>
      <SectionHead title="Tasks" aside={list.data?.count || undefined}
        action={canAdd ? { label: "New task", onPress: () => router.navigate({ pathname: "/tasks", params: { new: "1", household: householdId } }) } : undefined} />
      <PagedList load={list} empty={canAdd ? "No open tasks." : "Nothing for you."} emptyIcon={ListTodo}>
        {(rows) => (
          <Rows>
            {rows.map((t) => (
              <Row key={t.id} icon={ListTodo} title={t.title} status={taskStatus(t, colors)} metaDanger={t.overdue}
                meta={[t.for_name ? `For ${t.for_name}` : doers(t).length ? anyOf(doers(t).map(nameOf)) : "Nobody yet", t.due_date ? formatDueAt(t.due_date, t.due_time, t.overdue) : null].filter(Boolean).join(" · ")}
                onPress={() => router.push({ pathname: "/task/[id]", params: { id: t.id } })} />
            ))}
          </Rows>
        )}
      </PagedList>
    </View>
  );
}
