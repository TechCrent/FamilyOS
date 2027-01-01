import { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { PeopleSheet } from "@/design/PeopleSheet";
import { addEach } from "@/lib/addMany";
import { ReportRows, type ReportRow } from "@/design/ReportRows";
import type { HomeWidget } from "@/design/HomeExtras";
import { ActionSheet, Body, Card, ErrorNote, Meta, PrimaryButton, Screen, SecondaryButton, SectionHead, Skeleton, Tag, Title, ToggleRow, useToast } from "@/design/ui";
import { errorText, NO_ACCESS } from "@/lib/api";
import { useAssistantStatus, PART_LABEL, type AnswerPart } from "@/lib/assistant";
import { formatDateTime } from "@/lib/format";
import { useMemberNames } from "@/lib/members";
import { pickRecord } from "@/lib/pickRecord";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

type Definition = { id: string; title: string; description: string; source_codes: string[]; monthly: boolean };
type Result = { source: string; title: string; unit: string; chart?: string; summable?: boolean; tone?: string; status: string; rows: ReportRow[]; kind?: string; assumptions?: string[]; suppressed_groups: number };
type Run = { id: string; created_at: string; status: string; notice: string; results: Result[] };

/** One report: run it for your own figures, pick it for your monthly summary, share it, or ask for it explained. */
export default function ReportScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { call, session } = useSession();
  const toast = useToast();
  const assistant = useAssistantStatus();
  const { members } = useMemberNames();
  const list = useApi<Definition[]>("/analytics/reports/");
  const onHome = useApi<HomeWidget[]>("/dashboards/home/widgets/");
  const picked = pickRecord(list.data, id);
  const def = picked.state === "found" ? picked.record : null;
  const shownOnHome = (onHome.data || []).some((w) => w.kind === "report" && w.item_id === id);
  const [run, setRun] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [explained, setExplained] = useState<AnswerPart[] | null>(null);
  const [homeChoice, setHomeChoice] = useState<boolean | null>(null);

  const loadLatest = useCallback(async () => {
    try {
      const runs = await call<Run[]>(`/analytics/reports/${id}/runs/`);
      if (runs[0]) setRun(runs[0]);
    } catch {
      /* no runs yet */
    }
  }, [call, id]);
  useEffect(() => void loadLatest(), [loadLatest]);
  useRefocus(() => void Promise.all([loadLatest(), list.reload(), onHome.reload()]));

  async function runNow() {
    setBusy(true);
    try {
      setRun(await call<Run>(`/analytics/reports/${id}/run/`, { method: "POST" }));
      setExplained(null);
    } catch (err) {
      toast(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  if (!def) {
    const note = list.error || (picked.state === "missing" ? NO_ACCESS : "");
    return <Screen back title=" ">{note ? <ErrorNote message={note} onRetry={list.error ? list.refresh : undefined} /> : <Skeleton rows={3} />}</Screen>;
  }
  const people = (members.data || []).filter((m) => m.username && m.username !== session?.username).map((m) => ({ username: m.username as string, name: m.display_name }));

  return (
    <Screen name={def.title} back>
      <Title size={25}>{def.title}</Title>
      {def.description ? <Meta style={{ marginTop: 6 }}>{def.description}</Meta> : null}
      <View style={{ marginTop: 14, gap: 10 }}>
        <PrimaryButton label={run ? "Run again" : "Run it"} onPress={() => void runNow()} busy={busy} />
        <ToggleRow label="Include in my monthly summary" value={def.monthly}
          onChange={async (v) => {
            try {
              await call(`/analytics/reports/${id}/monthly/`, { method: "PUT", body: JSON.stringify({ monthly: v }) });
              void list.reload();
            } catch (err) {
              toast(errorText(err));
            }
          }} />
        <Meta>The summary arrives on the 1st of each month, in the app.</Meta>
        {onHome.data ? (
          <ToggleRow label="Show on Home" value={homeChoice ?? shownOnHome}
            onChange={async (v) => {
              setHomeChoice(v);
              try {
                if (v) await call("/dashboards/home/widgets/", { method: "POST", body: JSON.stringify({ kind: "report", id }) });
                else await call(`/dashboards/home/widgets/?kind=report&id=${id}`, { method: "DELETE" });
              } catch (err) {
                toast(errorText(err));
              }
              await onHome.reload();
              setHomeChoice(null);
            }} />
        ) : null}
      </View>

      {run ? (
        <>
          <SectionHead title="Figures" aside={formatDateTime(run.created_at)} />
          {run.results.map((r) => (
            <Card key={r.source} style={{ marginBottom: 12 }}>
              <View style={{ padding: 14, gap: 8 }}>
                <Body style={{ fontWeight: "600" }}>{r.title}</Body>
                {r.status === "not_allowed" ? <Meta>Not shown to you.</Meta> : r.status === "skipped" ? <Meta>Switched off for the family.</Meta>
                  : r.status === "failed" ? <Meta>Couldn't be worked out this time.</Meta>
                  : <ReportRows rows={r.rows} unit={r.unit} chart={r.chart} summable={r.summable} tone={r.tone} title={r.title} provenance={{ kind: r.kind, assumptions: r.assumptions, suppressed_groups: r.suppressed_groups }} />}
              </View>
            </Card>
          ))}
          <Meta>{run.notice}</Meta>
          <View style={{ marginTop: 12, flexDirection: "row", alignItems: "center", gap: 8 }}>
            <View style={{ flex: 1 }}>
              <SecondaryButton label="Explain this report" disabled={!assistant.data?.available}
                onPress={async () => {
                  try {
                    const res = await call<{ parts: AnswerPart[] }>(`/assistant/explain/report-runs/${run.id}/`, { method: "POST" });
                    setExplained(res.parts);
                  } catch (err) {
                    toast(errorText(err));
                  }
                }} />
            </View>
            {assistant.data && !assistant.data.available ? <Tag label={assistant.data.status === "coming_soon" ? "Coming soon" : assistant.data.label} /> : null}
          </View>
          {explained ? explained.map((p, i) => <Meta key={i} style={{ marginTop: 6 }}>{`${PART_LABEL[p.kind]}: ${p.text}`}</Meta>) : null}
        </>
      ) : <Meta style={{ marginTop: 16 }}>Not run yet. Running it works out your own figures now.</Meta>}

      <SectionHead title="More" />
      <View style={{ gap: 10 }}>
        <SecondaryButton label="Share this report" onPress={() => setSharing(true)} />
        <Meta>They see only the figures they're allowed to.</Meta>
        <SecondaryButton label="Delete this report" danger onPress={() => setDeleting(true)} />
      </View>

      <PeopleSheet open={sharing} title="Share with" people={people} submitLabel={(n) => (n > 1 ? `Share with ${n} people` : "Share")} onClose={() => setSharing(false)}
        onSubmit={async (usernames) => {
          const names = new Map(people.map((p) => [p.username, p.name]));
          await addEach(usernames, (k) => names.get(k) || k, (username) => call(`/analytics/reports/${id}/share/`, { method: "POST", body: JSON.stringify({ username }) }), errorText);
          toast("Shared");
        }} />
      <ActionSheet open={deleting} title="Delete this report?" onClose={() => setDeleting(false)} actions={[{
        label: "Delete", destructive: true, onPress: async () => {
          try {
            await call(`/analytics/reports/${id}/`, { method: "DELETE" });
            router.back();
          } catch (err) {
            toast(errorText(err));
          }
        },
      }]} />
    </Screen>
  );
}
