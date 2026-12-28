import { useMemo, useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { ListChecks, Play } from "lucide-react-native";
import { PeopleSheet } from "@/design/PeopleSheet";
import { Empty, ErrorNote, Row, Rows, Screen, SecondaryButton, SectionHead, Sheet, Skeleton, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { useMemberNames } from "@/lib/members";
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
  const [chosen, setChosen] = useState<Template | null>(null);
  const { members, me } = useMemberNames();
  const people = useMemo(() => (members.data || []).filter((m) => m.username && m.username !== me && !m.is_deceased)
    .map((m) => ({ username: m.username as string, name: m.display_name })), [members.data, me]);
  useRefocus(() => void runs.reload());

  async function start(t: Template, participants: string[]) {
    const made = await call<Run>("/workflows/runs/", { method: "POST", body: JSON.stringify({ template: t.code, participants }) });
    setChosen(null);
    router.push({ pathname: "/workflow/[id]", params: { id: made.id } });
  }

  async function startAlone(t: Template) {
    setChosen(null);
    try {
      await start(t, []);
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
            <Row icon={Play} title={t.title} meta={t.description} onPress={() => { setChoosing(false); setChosen(t); }} />
          </Rows>
        ))}
      </Sheet>
      <PeopleSheet open={Boolean(chosen)} title="Who is taking part?" intro="They're told, and can see it and do its steps." people={people}
        submitLabel={(n) => (n ? `Start with ${n} ${n === 1 ? "person" : "people"}` : "Choose people")}
        onClose={() => setChosen(null)} onSubmit={(usernames) => start(chosen!, usernames)}>
        <View style={{ marginTop: 12 }}><SecondaryButton label="Start on my own" onPress={() => void startAlone(chosen!)} /></View>
      </PeopleSheet>
    </Screen>
  );
}
