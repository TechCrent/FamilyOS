import { useEffect, useState } from "react";
import { View } from "react-native";
import { LayoutDashboard } from "lucide-react-native";
import { Chart } from "@/design/Chart";
import { Card, Empty, ErrorNote, LinkButton, Meta, Row, Rows, Screen, SectionHead, Skeleton } from "@/design/ui";
import { errorText } from "@/lib/api";
import { labelFor } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";

type Placement = { id: string; title_override: string; position_x: number; position_y: number; widget: { title: string } };
type Board = { id: string; title: string; owner?: string | null; widgets: Placement[] };
type Figure = {
  label?: string; value?: unknown; status?: string;
  // D19 datasets also send their rows and chart form, drawn small here.
  rows?: { label: string; value: number | null; suppressed?: boolean }[]; chart?: string; unit?: string; summable?: boolean; tone?: string;
  provenance?: { kind?: string; suppressed_groups?: number };
};

/**
 * Boards shared with you (Batch 15, G4). Read-only: every figure is worked out from what you may see, and
 * anything you can't see says so. Only the person who made a board can change it.
 */
export default function BoardsScreen() {
  const { call } = useSession();
  const boards = useApi<Board[]>("/dashboards/?shared=true");
  useRefocus(() => void boards.reload());
  const [open, setOpen] = useState<Board | null>(null);
  const [figures, setFigures] = useState<Record<string, Figure | null>>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    let live = true;
    setFigures({});
    setError(null);
    Promise.all(open.widgets.map(async (p) => {
      try {
        const r = await call<{ data: Figure }>(`/dashboards/${open.id}/widgets/${p.id}/data/`);
        return [p.id, r.data] as const;
      } catch (err) {
        if (live) setError(errorText(err));
        return [p.id, { status: "failed" }] as const;
      }
    })).then((rows) => live && setFigures(Object.fromEntries(rows)));
    return () => { live = false; };
  }, [call, open]);

  const widgets = [...(open?.widgets || [])].sort((a, b) => a.position_y - b.position_y || a.position_x - b.position_x);

  return (
    <Screen back bell={false} title={open ? open.title : "Boards"} onRefresh={boards.refresh} refreshing={boards.refreshing}>
      {open ? (
        <>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 12, marginTop: 12 }}>
            <View style={{ flex: 1 }}><Meta>{open.owner ? `Shared by ${open.owner}. ` : ""}Figures come from what you can see.</Meta></View>
            <LinkButton label="All boards" onPress={() => setOpen(null)} />
          </View>
          {error ? <View style={{ marginTop: 12 }}><ErrorNote message={error} /></View> : null}
          {widgets.length ? widgets.map((p) => {
            const fig = figures[p.id];
            const title = p.title_override || p.widget.title;
            return (
              <View key={p.id} style={{ marginTop: 12 }}>
                <Card style={{ paddingHorizontal: 18, paddingVertical: 14 }}>
                  <Meta>{title}</Meta>
                  {fig === undefined ? <Skeleton rows={1} /> : fig?.chart && fig.rows?.some((r) => !r.suppressed && r.value !== null)
                    && fig.status !== "not_available" && fig.status !== "failed" ? (
                    <View style={{ marginTop: 10 }}>
                      <Chart compact chart={fig.chart} rows={fig.rows} unit={fig.unit} summable={fig.summable}
                        estimate={fig.provenance?.kind === "estimate"} title={title}
                        partial={(fig.provenance?.suppressed_groups ?? 0) > 0} tone={fig.tone} />
                    </View>
                  ) : (
                    <SectionHead
                      title={fig?.status === "not_available" ? "Not available to you" : fig?.status === "failed" ? "Couldn't load" : String(fig?.value ?? "-")}
                    />
                  )}
                  {fig?.label && fig.label !== title && fig.status !== "not_available" ? <Meta>{labelFor(fig.label)}</Meta> : null}
                </Card>
              </View>
            );
          }) : <Empty icon={LayoutDashboard}>This board has nothing on it yet.</Empty>}
        </>
      ) : boards.loading && !boards.data ? <Skeleton rows={2} /> : boards.error ? <ErrorNote message={boards.error} onRetry={boards.refresh} /> : boards.data?.length ? (
        <>
          <SectionHead title="Shared with you" aside={boards.data.length} />
          <Rows>
            {boards.data.map((b) => (
              <Row key={b.id} icon={LayoutDashboard} title={b.title}
                meta={[b.owner ? `From ${b.owner}` : null, `${b.widgets.length} ${b.widgets.length === 1 ? "figure" : "figures"}`].filter(Boolean).join(" · ")}
                onPress={() => setOpen(b)} />
            ))}
          </Rows>
        </>
      ) : <Empty icon={LayoutDashboard}>No one has shared a board with you yet.</Empty>}
    </Screen>
  );
}
