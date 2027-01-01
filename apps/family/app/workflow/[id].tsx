import { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { router, useLocalSearchParams, type Href } from "expo-router";
import { CircleCheck, CircleDashed, CircleMinus, Clock, Hourglass, Link2, Lock, XCircle } from "lucide-react-native";
import { ReasonSheet } from "@/design/forms";
import { ActionSheet, Body, ErrorNote, Meta, PrimaryButton, Row, Rows, Screen, SecondaryButton, SectionHead, Sheet, Skeleton, Title, useToast, type SheetAction } from "@/design/ui";
import { errorText, loadError } from "@/lib/api";
import { formatDateTime, formatMoney } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useRefocus } from "@/lib/useRefocus";

type Step = {
  key: string; title: string; restricted: boolean; status: string; status_label?: string; area?: string; gate?: boolean; optional?: boolean;
  done_by?: string | null; done_at?: string | null; note?: string; linked?: { reference: string; status: string } | null;
};
type Run = {
  id: string; title: string; status: string; status_label: string; started_by: string | null; started_at: string;
  stopped_because?: string | null; cancelled_because?: string | null; steps: Step[]; done: number; total: number;
  /** Who takes part besides whoever started it. */
  people?: string[];
};
type Candidate = { id: string; reference: string; description: string; amount: string; currency: string; fund: string; status: string };

/** Where each step is done: the area's own screen, with its own form and rules. */
const AREA: Record<string, Href> = {
  households: "/households", contacts: "/contacts", calendar: "/calendar", tasks: "/tasks", finance: "/finance",
  messages: "/messages", education: "/education", documents: "/documents", properties: "/properties",
};

const ICON = { done: CircleCheck, skipped: CircleMinus, ready: CircleDashed, waiting: Clock, waiting_approval: Hourglass, refused: XCircle, cancelled: XCircle };

/** One workflow: its steps, who did what, and the step you can do next. */
export default function WorkflowScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { call } = useSession();
  const toast = useToast();
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [menu, setMenu] = useState<Step | null>(null);
  const [linking, setLinking] = useState<{ step: Step; options: Candidate[] } | null>(null);
  const [cancelling, setCancelling] = useState(false);

  const load = useCallback(async () => {
    try {
      setRun(await call<Run>(`/workflows/runs/${id}/`));
      setError(null);
    } catch (err) {
      setError(loadError(err, "Could not load the workflow"));
    }
  }, [call, id]);
  useEffect(() => void load(), [load]);
  useRefocus(() => void load());

  async function act(step: Step, action: "done" | "link" | "skip", body: object = {}) {
    try {
      setRun(await call<Run>(`/workflows/runs/${id}/steps/${step.key}/${action}/`, { method: "POST", body: JSON.stringify(body) }));
    } catch (err) {
      toast(errorText(err));
    }
  }

  async function startLink(step: Step) {
    try {
      const options = await call<Candidate[]>(`/workflows/runs/${id}/steps/${step.key}/candidates/`);
      setLinking({ step, options });
    } catch (err) {
      toast(errorText(err));
    }
  }

  if (!run) return <Screen back title=" ">{error ? <ErrorNote message={error} onRetry={() => void load()} /> : <Skeleton rows={4} />}</Screen>;

  const running = run.status === "active";
  const actions = (s: Step): SheetAction[] => [
    ...(s.area ? [{ label: "Open where it's done", onPress: () => router.push(AREA[s.area!] || "/home") }] : []),
    ...(running && s.status === "ready" && !s.gate ? [{ label: "Mark as done", onPress: () => void act(s, "done") }] : []),
    ...(running && s.status === "ready" && s.gate ? [{ label: "Link my money request", onPress: () => void startLink(s) }] : []),
    ...(running && s.status === "ready" && s.optional ? [{ label: "Not needed", onPress: () => void act(s, "skip") }] : []),
  ];

  return (
    <Screen name={run.title} back onRefresh={() => void load()}>
      <Title size={25}>{run.title}</Title>
      <Meta style={{ marginTop: 6 }}>{`${run.status_label} · ${run.done} of ${run.total} steps done · started by ${run.started_by || "someone"} ${formatDateTime(run.started_at)}`}</Meta>
      {run.people?.length ? <Meta style={{ marginTop: 4 }}>{`Taking part: ${run.people.join(", ")}`}</Meta> : null}
      {run.stopped_because ? <View style={{ marginTop: 12 }}><ErrorNote message={`Stopped: ${run.stopped_because}.`} /></View> : null}
      {run.cancelled_because ? <Meta style={{ marginTop: 12 }}>{`Cancelled: ${run.cancelled_because}`}</Meta> : null}

      <SectionHead title="Steps" />
      <Rows>
        {run.steps.map((s) => {
          const Icon = s.restricted ? Lock : ICON[s.status as keyof typeof ICON] || CircleDashed;
          const meta = s.restricted ? "You can't see this step's details." : [
            s.status_label,
            s.done_by ? `${s.done_by}${s.done_at ? `, ${formatDateTime(s.done_at)}` : ""}` : null,
            s.linked ? `Request ${s.linked.reference}: ${s.linked.status}` : null,
            s.note || null,
          ].filter(Boolean).join(" · ");
          return (
            <Row key={s.key} icon={Icon} title={s.title} meta={meta} strong={s.status === "ready"}
              onPress={s.restricted ? undefined : () => setMenu(s)} />
          );
        })}
      </Rows>
      {running ? (
        <View style={{ marginTop: 20 }}>
          <SecondaryButton label="Cancel this workflow" onPress={() => setCancelling(true)} />
          <Meta style={{ marginTop: 6 }}>Steps already done are not undone.</Meta>
        </View>
      ) : null}

      <ActionSheet open={Boolean(menu)} title={menu?.title || ""} actions={menu ? actions(menu) : []} onClose={() => setMenu(null)} />
      <Sheet open={Boolean(linking)} title="Link your money request" onClose={() => setLinking(null)}>
        {linking?.options.length ? (
          <Rows>
            {linking.options.map((c) => (
              <Row key={c.id} icon={Link2} title={`${c.description} · ${formatMoney(c.amount, c.currency)}`} meta={`${c.fund} · ${c.reference} · ${c.status}`}
                onPress={() => { const step = linking.step; setLinking(null); void act(step, "link", { id: c.id }); }} />
            ))}
          </Rows>
        ) : (
          <>
            <Body>You haven't asked a fund for money since this workflow started.</Body>
            <View style={{ marginTop: 12 }}><PrimaryButton label="Ask a fund for money" onPress={() => { setLinking(null); router.push("/finance"); }} /></View>
          </>
        )}
        <Meta style={{ marginTop: 8 }}>If the request is refused, the workflow stops.</Meta>
      </Sheet>
      <ReasonSheet open={cancelling} title="Cancel this workflow" prompt="Why are you cancelling it?" submitLabel="Cancel the workflow" required
        destructive onClose={() => setCancelling(false)}
        onSubmit={async (reason) => {
          const res = await call<Run & { already_done: string[] }>(`/workflows/runs/${id}/cancel/`, { method: "POST", body: JSON.stringify({ reason }) });
          setCancelling(false);
          setRun(res);
          toast(res.already_done.length ? `Cancelled. Already done: ${res.already_done.join("; ")}` : "Cancelled. Nothing had been done yet.");
        }} />
    </Screen>
  );
}
