import { useEffect, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { router } from "expo-router";
import { BarChart3, Lightbulb, X } from "lucide-react-native";
import { errorText } from "@/lib/api";
import { formatRelative } from "@/lib/format";
import { useSession } from "@/lib/session";
import { statusLabel, taskTone } from "@/lib/tasks";
import { useApi } from "@/lib/useApi";
import { useRefocus } from "@/lib/useRefocus";
import { FONT } from "./fonts";
import { useTheme } from "./theme";
import { ActionSheet, Card, Meta, Row, Rows, SectionHead, useToast } from "./ui";

type Target = { kind: string; id: string; at?: string };
type Suggestion = { key: string; kind: string; tone: "danger" | "warning" | "success" | "neutral"; title: string; why: string; open: Target };
type Figure = { title: string; status: string; total: number | string | null; unit: string; kind: string };
type WidgetData = {
  label: string; status: string; value?: number | null; open?: Target; ran_at?: string | null; figures?: Figure[];
  target?: string; direction?: string; unit?: string; kind?: string;
};
export type HomeWidget = { id: string; kind: "report" | "kpi"; item_id: string; data: WidgetData };

/** Home's dot colours, for "For you" and "Your tasks" alike. */
export function homeDots(colors: ReturnType<typeof useTheme>["colors"]) {
  return { danger: colors.danger, warning: "#C9A227", success: colors.success, neutral: colors["text-muted"] };
}

/** A task's status with its colour, the same on Home, in the lists and on the task itself. */
export function taskStatus(task: { status: string; overdue?: boolean }, colors: ReturnType<typeof useTheme>["colors"]) {
  const tone = taskTone(task);
  return { label: statusLabel(task.status), tone, dot: homeDots(colors)[tone] };
}

/** Where a Home suggestion or widget leads. */
function open(t?: Target) {
  if (!t) return;
  if (t.kind === "task") router.push({ pathname: "/task/[id]", params: { id: t.id } });
  else if (t.kind === "approval") router.push({ pathname: "/approval/[id]", params: { id: t.id } });
  else if (t.kind === "event") router.push({ pathname: "/event/[id]", params: t.at ? { id: t.id, at: t.at } : { id: t.id } });
  else if (t.kind === "property") router.push({ pathname: "/property/[id]", params: { id: t.id } });
  else if (t.kind === "business") router.push({ pathname: "/business/[id]", params: { id: t.id } });
  else if (t.kind === "report") router.push({ pathname: "/report/[id]", params: { id: t.id } });
  else if (t.kind === "kpi") router.push("/reports");
  else if (t.kind === "area" && t.id === "welfare") router.push("/welfare");
}

/** Batch 14: plain-rule suggestions. Each says why it's here; Dismiss hides it until its record changes. */
export function SuggestionsOnHome({ refreshKey = 0 }: { refreshKey?: number }) {
  const { call } = useSession();
  const toast = useToast();
  const { colors } = useTheme();
  const list = useApi<Suggestion[]>("/dashboards/home/suggestions/");
  const [hidden, setHidden] = useState<string[]>([]);
  useRefocus(() => void list.reload());
  const { reload } = list;
  useEffect(() => {
    if (refreshKey) void reload();
  }, [refreshKey, reload]);

  const rows = (list.data || []).filter((s) => !hidden.includes(s.key));
  if (list.forbidden || !rows.length) return null;

  async function dismiss(s: Suggestion) {
    setHidden((h) => [...h, s.key]);
    try {
      await call("/dashboards/home/suggestions/dismiss/", { method: "POST", body: JSON.stringify({ key: s.key }) });
    } catch (err) {
      setHidden((h) => h.filter((k) => k !== s.key));
      toast(errorText(err));
    }
  }

  const dot = homeDots(colors);
  return (
    <>
      <SectionHead title="For you" aside={rows.length} />
      <Card>
        {rows.map((s, i) => (
          <View key={s.key} style={{ flexDirection: "row", alignItems: "flex-start", borderTopWidth: i ? 1 : 0, borderTopColor: colors.border }}>
            <Pressable accessibilityRole="button" accessibilityLabel={`${s.title}. ${s.why}`} onPress={() => open(s.open)}
              style={({ pressed }) => ({ flex: 1, flexDirection: "row", gap: 12, paddingVertical: 14, paddingLeft: 16, opacity: pressed ? 0.6 : 1 })}>
              <View style={{ width: 8, height: 8, borderRadius: 4, marginTop: 8, backgroundColor: dot[s.tone] || dot.neutral }} />
              <View style={{ flex: 1 }}>
                <Text style={{ color: colors.text, fontFamily: FONT.strong, fontSize: 15 }}>{s.title}</Text>
                <Text style={{ color: colors["text-muted"], fontFamily: FONT.body, fontSize: 13, lineHeight: 18, marginTop: 2 }}>{s.why}</Text>
              </View>
            </Pressable>
            <Pressable accessibilityRole="button" accessibilityLabel={`Dismiss: ${s.title}`} hitSlop={8} onPress={() => void dismiss(s)}
              style={({ pressed }) => ({ padding: 16, opacity: pressed ? 0.5 : 1 })}>
              <X size={18} color={colors["text-muted"]} />
            </Pressable>
          </View>
        ))}
      </Card>
    </>
  );
}

function number(v: number | string | null | undefined) {
  if (v === null || v === undefined || v === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n.toLocaleString("en-GB", { maximumFractionDigits: 2 }) : String(v);
}

/** One line of figures for a widget: what D19 already worked out, never recomputed here. */
function summary(w: HomeWidget): string {
  const d = w.data;
  if (w.kind === "kpi") {
    if (d.status === "met" || d.status === "missed") {
      const target = `${d.direction === "at_most" ? "at most" : "at least"} ${number(d.target)}`;
      return `${number(d.value)}${d.unit ? ` ${d.unit}` : ""}, target ${target}`;
    }
    return d.status === "failed" ? "Couldn't be worked out this time" : "Not enough to judge yet";
  }
  if (d.status === "not_run") return "Not run yet";
  const shown = (d.figures || []).filter((f) => f.status === "ok" && number(f.total) !== null);
  const line = shown.slice(0, 2).map((f) => `${f.title}: ${number(f.total)}${f.unit ? ` ${f.unit}` : ""}${f.kind === "estimate" ? " (estimate)" : ""}`).join(" · ");
  const when = d.ran_at ? `Run ${formatRelative(d.ran_at)}` : "";
  return [line, when].filter(Boolean).join(" · ") || "Open to see the figures";
}

/** Batch 14: your saved reports and KPIs on Home. Hold one to take it off. */
export function ReportsOnHome({ refreshKey = 0 }: { refreshKey?: number }) {
  const { call } = useSession();
  const toast = useToast();
  const list = useApi<HomeWidget[]>("/dashboards/home/widgets/");
  const [menu, setMenu] = useState<HomeWidget | null>(null);
  useRefocus(() => void list.reload());
  const { reload } = list;
  useEffect(() => {
    if (refreshKey) void reload();
  }, [refreshKey, reload]);
  const rows = list.data || [];
  if (list.forbidden || !rows.length) return null;
  return (
    <>
      <SectionHead title="Your reports" aside={rows.length} action={{ label: "All reports", onPress: () => router.push("/reports") }} />
      <Rows>
        {rows.map((w) => (
          <Row key={w.id} icon={w.kind === "kpi" ? Lightbulb : BarChart3} title={w.data.label} meta={summary(w)}
            status={w.kind === "kpi" && (w.data.status === "met" || w.data.status === "missed")
              ? { label: w.data.status === "met" ? "On target" : "Off target", tone: w.data.status === "met" ? "success" : "warning" } : null}
            onPress={() => open(w.data.open)} onLongPress={() => setMenu(w)}
            accessibilityLabel={`${w.data.label}. ${summary(w)}. Hold for more options`} />
        ))}
      </Rows>
      <Meta style={{ marginTop: 6 }}>Hold a report to take it off Home.</Meta>
      <ActionSheet open={Boolean(menu)} title={menu?.data.label || ""} onClose={() => setMenu(null)} actions={[
        { label: "Open", onPress: () => open(menu?.data.open) },
        {
          label: "Take off Home", onPress: async () => {
            if (!menu) return;
            try {
              await call(`/dashboards/home/widgets/${menu.id}/`, { method: "DELETE" });
              void list.reload();
            } catch (err) {
              toast(errorText(err));
            }
          },
        },
      ]} />
    </>
  );
}
