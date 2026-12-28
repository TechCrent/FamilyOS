import { useState } from "react";
import { View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { Calculator, Trash2 } from "lucide-react-native";
import { ChoiceSheet } from "@/design/ChoiceSheet";
import { ReportRows } from "@/design/ReportRows";
import { ActionSheet, Card, Empty, ErrorNote, Meta, Row, Rows, Screen, SectionHead, Skeleton, Title, useToast } from "@/design/ui";
import { errorText } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { Entity } from "@/lib/finance";
import { useApi } from "@/lib/useApi";

type Plan = { id: string; title: string; book_id: string; months: number; updated_at: string };
type Projection = {
  id: string; title: string; book: string; currency: string; months: number; monthly_in_change: string; monthly_out_change: string;
  one_offs: { month: number; amount: string; label: string }[]; rows: { label: string; value: number }[];
  provenance: { kind: string; assumptions: string[]; baseline: { monthly_in: number; monthly_out: number } };
};

const NUMBER = (v: string) => (v && Number.isNaN(Number(v)) ? "Write a number, e.g. 250 or -250." : null);

/**
 * What-if planning (D19 Phase 4): finance only, private to you, and it changes nothing. Starts from what the book
 * holds now and its average month, then applies your changes. Every figure is an estimate.
 */
export default function WhatIfScreen() {
  const { book } = useLocalSearchParams<{ book: string }>();
  const { call } = useSession();
  const toast = useToast();
  // Opened from a book's reports it plans for that book; opened from elsewhere it asks which.
  const plans = useApi<Plan[]>(book ? `/analytics/scenarios/?book=${book}` : "/analytics/scenarios/");
  const books = useApi<Entity[]>(book ? null : "/finance/entities/");
  const bookChoices = (books.data || []).filter((e) => e.access.view && !e.access.minor).map((e) => ({ id: e.id, label: e.name }));
  const [confirmDelete, setConfirmDelete] = useState<Plan | null>(null);
  const [shown, setShown] = useState<Projection | null>(null);
  const [editing, setEditing] = useState<Projection | "new" | null>(null);
  const [menu, setMenu] = useState<Plan | null>(null);

  async function open(id: string) {
    try {
      setShown(await call<Projection>(`/analytics/scenarios/${id}/`));
    } catch (err) {
      toast(errorText(err));
    }
  }

  const initial = editing && editing !== "new" ? editing : null;
  return (
    <Screen back title="What-if plans" lead="Try changes privately. Nothing is recorded."
      action={{ icon: Calculator, label: "New plan", onPress: () => setEditing("new") }} onRefresh={plans.refresh} refreshing={plans.refreshing}>
      {shown ? (
        <Card style={{ marginTop: 12 }}>
          <View style={{ padding: 16, gap: 8 }}>
            <Title size={20}>{shown.title}</Title>
            <Meta>{`${shown.book} · ${shown.currency} · ${shown.months} months · usual month: ${shown.provenance.baseline.monthly_in.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} in, ${shown.provenance.baseline.monthly_out.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} out`}</Meta>
            <ReportRows rows={shown.rows} unit="amount" chart="area" summable={false} title={shown.title} provenance={shown.provenance} />
          </View>
        </Card>
      ) : null}
      <SectionHead title="Your plans" aside={plans.data?.length || undefined} action={{ label: "New", onPress: () => setEditing("new") }} />
      {plans.loading ? <Skeleton rows={2} /> : plans.error ? <ErrorNote message={plans.error} onRetry={plans.refresh} /> : plans.data?.length ? (
        <Rows>
          {plans.data.map((p) => (
            <Row key={p.id} icon={Calculator} title={p.title} meta={`${p.months} months`} onPress={() => void open(p.id)} onLongPress={() => setMenu(p)} />
          ))}
        </Rows>
      ) : <Empty icon={Calculator}>No plans yet. Only you will see the ones you make.</Empty>}

      <ChoiceSheet open={Boolean(editing)} title={initial ? "Change the plan" : "New what-if plan"} submitLabel="See the estimate"
        intro="Changes are per month, on top of the book's usual month. Use a minus sign for less."
        fields={[
          ...(book || initial ? [] : [{ name: "book_id", label: "Book", kind: "choice" as const, required: true, initial: bookChoices[0]?.id || "", options: bookChoices }]),
          { name: "title", label: "Name", required: true, initial: initial?.title || "" },
          { name: "months", label: "Months ahead (1 to 36)", initial: String(initial?.months || 12), check: NUMBER },
          { name: "monthly_in_change", label: "Change to money in each month", initial: initial?.monthly_in_change || "", check: NUMBER },
          { name: "monthly_out_change", label: "Change to money out each month", initial: initial?.monthly_out_change || "", check: NUMBER },
          { name: "one_off_month", label: "One-off: in which month (optional)", initial: initial?.one_offs[0] ? String(initial.one_offs[0].month) : "", check: NUMBER },
          { name: "one_off_amount", label: "One-off amount, minus for a cost (optional)", initial: initial?.one_offs[0]?.amount || "", check: NUMBER },
        ]}
        onClose={() => setEditing(null)}
        onSubmit={async (v) => {
          const body = {
            book_id: book || v.book_id, title: v.title, months: Number(v.months || 12),
            monthly_in_change: v.monthly_in_change || 0, monthly_out_change: v.monthly_out_change || 0,
            one_offs: v.one_off_month && v.one_off_amount ? [{ month: Number(v.one_off_month), amount: v.one_off_amount, label: "One-off" }] : [],
          };
          const res = initial
            ? await call<Projection>(`/analytics/scenarios/${initial.id}/`, { method: "PUT", body: JSON.stringify(body) })
            : await call<Projection>("/analytics/scenarios/", { method: "POST", body: JSON.stringify(body) });
          setShown(res);
          void plans.reload();
        }} />
      <ActionSheet open={Boolean(menu)} title={menu?.title || ""} onClose={() => setMenu(null)} actions={menu ? [
        { label: "Change it", onPress: async () => { const p = await call<Projection>(`/analytics/scenarios/${menu.id}/`); setEditing(p); } },
        { label: "Delete", icon: Trash2, destructive: true, onPress: () => setConfirmDelete(menu) },
      ] : []} />
      <ActionSheet open={Boolean(confirmDelete)} title={confirmDelete ? `Delete "${confirmDelete.title}"?` : ""} onClose={() => setConfirmDelete(null)}
        actions={confirmDelete ? [{ label: "Delete the plan", icon: Trash2, destructive: true, onPress: async () => {
          const p = confirmDelete;
          try {
            await call(`/analytics/scenarios/${p.id}/`, { method: "DELETE" });
            if (shown?.id === p.id) setShown(null);
            toast("Plan deleted");
            void plans.reload();
          } catch (err) {
            toast(errorText(err));
          }
        } }] : []} />
    </Screen>
  );
}
