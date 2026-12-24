import { useState } from "react";
import { router } from "expo-router";
import { ListChecks, Play } from "lucide-react-native";
import { Empty, ErrorNote, Meta, Row, Rows, Screen, SectionHead, Sheet, Skeleton, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

type Template = { code: string; title: string; description: string; steps: string[] };
type Run = { id: string; title: string; status: string; status_label: string; done: number; total: number; started_by: string | null };

/**
 * Workflows (Batch 8.4): checklists across areas, from templates written for the family. Each step opens
 * the area where it's done; a person does every step. Nothing runs by itself.
 */
export default function WorkflowsScreen() {
  const { call } = useSession();
  const toast = useToast();
  const runs = useApi<Run[]>("/workflows/runs/");
  const templates = useApi<Template[]>("/workflows/templates/");
  const [choosing, setChoosing] = useState(false);
  useRefocus(() => void runs.reload());

  async function start(t: Template) {
    setChoosing(false);
    try {
      const made = await call<Run>("/workflows/runs/", { method: "POST", body: JSON.stringify({ template: t.code }) });
      router.push({ pathname: "/workflow/[id]", params: { id: made.id } });
    } catch (err) {
      toast(errorText(err));
    }
  }

  const open = (runs.data || []).filter((r) => r.status === "active");
  const closed = (runs.data || []).filter((r) => r.status !== "active");
  return (
    <Screen back title="Workflows" lead="Step-by-step checklists."
      action={{ icon: Play, label: "Start a workflow", onPress: () => setChoosing(true) }} onRefresh={runs.refresh} refreshing={runs.refreshing}>
      {runs.loading ? <Skeleton rows={3} /> : runs.error ? <ErrorNote message={runs.error} onRetry={runs.refresh} /> : (
        <>
          <SectionHead title="In progress" aside={open.length || undefined} action={{ label: "Start", onPress: () => setChoosing(true) }} />
          {open.length ? (
            <Rows>
              {open.map((r) => (
                <Row key={r.id} icon={ListChecks} title={r.title} meta={`${r.done} of ${r.total} steps done`}
                  onPress={() => router.push({ pathname: "/workflow/[id]", params: { id: r.id } })} />
              ))}
            </Rows>
          ) : <Empty icon={ListChecks}>None in progress. Tap Start to begin one.</Empty>}
          {closed.length ? (
            <>
              <SectionHead title="Finished, stopped or cancelled" aside={closed.length} />
              <Rows>
                {closed.map((r) => (
                  <Row key={r.id} icon={ListChecks} title={r.title} meta={r.status_label} strong={false}
                    onPress={() => router.push({ pathname: "/workflow/[id]", params: { id: r.id } })} />
                ))}
              </Rows>
            </>
          ) : null}
        </>
      )}
      <Sheet open={choosing} title="Start a workflow" onClose={() => setChoosing(false)}>
        {(templates.data || []).map((t) => (
          <Rows key={t.code}>
            <Row icon={Play} title={t.title} meta={t.description} onPress={() => void start(t)} />
          </Rows>
        ))}
      </Sheet>
    </Screen>
  );
}
