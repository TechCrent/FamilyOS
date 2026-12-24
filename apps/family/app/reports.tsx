import { useState } from "react";
import { router } from "expo-router";
import { BarChart3, ClipboardCheck, Plus } from "lucide-react-native";
import { Empty, ErrorNote, Meta, Row, Rows, Screen, SectionHead, Sheet, Skeleton, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

type Definition = { id: string; title: string; description: string; source_codes: string[]; monthly: boolean };
type Template = { code: string; title: string; description: string; source_codes: string[] };
type Check = { area: string; check: string; count: number; where: string };

const AREA_ROUTE: Record<string, string> = {
  finance: "/finance", properties: "/properties", tasks: "/tasks", documents: "/documents", households: "/households",
};

/**
 * Reports (D19): your private reports, each worked out from what you may see. A book's own reports are in that
 * book, under Reports. Pick reports for your monthly summary on the 1st.
 */
export default function ReportsScreen() {
  const { call } = useSession();
  const toast = useToast();
  const mine = useApi<Definition[]>("/analytics/reports/");
  const templates = useApi<Template[]>("/analytics/templates/");
  const quality = useApi<Check[]>("/analytics/quality/");
  const [choosing, setChoosing] = useState(false);
  useRefocus(() => void mine.reload());

  async function make(t: Template) {
    setChoosing(false);
    try {
      const d = await call<Definition>("/analytics/reports/", { method: "POST", body: JSON.stringify({ title: t.title, template: t.code }) });
      router.push({ pathname: "/report/[id]", params: { id: d.id } });
    } catch (err) {
      toast(errorText(err));
    }
  }

  const gaps = (quality.data || []).filter((c) => c.count > 0);
  return (
    <Screen back title="Reports" lead="Only figures you're allowed to see."
      action={{ icon: Plus, label: "New report", onPress: () => setChoosing(true) }} onRefresh={mine.refresh} refreshing={mine.refreshing}>
      <SectionHead title="Your reports" aside={mine.data?.length || undefined} action={{ label: "New", onPress: () => setChoosing(true) }} />
      {mine.loading ? <Skeleton rows={3} /> : mine.error ? <ErrorNote message={mine.error} onRetry={mine.refresh} /> : mine.data?.length ? (
        <Rows>
          {mine.data.map((d) => (
            <Row key={d.id} icon={BarChart3} title={d.title} meta={[d.description || null, d.monthly ? "In your monthly summary" : null].filter(Boolean).join(" · ")}
              onPress={() => router.push({ pathname: "/report/[id]", params: { id: d.id } })} />
          ))}
        </Rows>
      ) : <Empty icon={BarChart3}>No reports yet. Start one from a ready-made report.</Empty>}

      {quality.data?.length ? (
        <>
          <SectionHead title="Records to tidy" aside={gaps.length || undefined} />
          <Rows>
            {quality.data.map((c) => (
              <Row key={`${c.area}-${c.check}`} icon={ClipboardCheck} title={c.check} meta={`${c.area} · ${c.count === 0 ? "None" : c.count}`}
                strong={c.count > 0} onPress={c.count && AREA_ROUTE[c.where] ? () => router.push(AREA_ROUTE[c.where] as never) : undefined} />
            ))}
          </Rows>
          <Meta style={{ marginTop: 6 }}>For the areas you manage.</Meta>
        </>
      ) : null}

      <Sheet open={choosing} title="Start from a ready-made report" onClose={() => setChoosing(false)}>
        <Rows>
          {(templates.data || []).map((t) => <Row key={t.code} icon={BarChart3} title={t.title} meta={t.description} onPress={() => void make(t)} />)}
        </Rows>
      </Sheet>
    </Screen>
  );
}
