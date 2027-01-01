import { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { Body, Card, ErrorNote, Meta, PrimaryButton, SecondaryButton, SectionHead, useToast } from "./ui";
import { ReasonSheet } from "./forms";
import { errorText } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { daysToRestore, type DeletedRow } from "@/lib/place";
import { LocalPages } from "./PagedList";
import { useSession } from "@/lib/session";

/** Loads a list from the places endpoints. An older server has none of them: the list is simply empty. */
function usePlaceList<T>(path: string): { rows: T[]; problem: string | null; reload: () => Promise<void> } {
  const { call } = useSession();
  const [rows, setRows] = useState<T[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const reload = useCallback(async () => {
    try {
      const out = await call<T[] | { results?: T[] }>(path);
      setRows(Array.isArray(out) ? out : out?.results || []);
      setProblem(null);
    } catch (err) {
      const status = (err as { status?: number }).status;
      setRows([]);
      setProblem(status === 404 || status === 403 ? null : errorText(err));
    }
  }, [call, path]);
  useEffect(() => { void reload(); }, [reload]);
  return { rows, problem, reload };
}

const KIND_WORD: Record<string, string> = { business: "Business", property: "Property", deal: "Deal", investment: "Investment" };

/** "Recently deleted" for businesses and properties, next to the one for money. Restore stays open for 30 days. */
export function DeletedPlaces({ onChanged }: { onChanged?: () => void }) {
  const { call } = useSession();
  const toast = useToast();
  const { rows, problem, reload } = usePlaceList<DeletedRow>("/places/deleted/");
  const [asking, setAsking] = useState<DeletedRow | null>(null);
  if (!rows.length) return problem ? <ErrorNote message={problem} onRetry={() => void reload()} /> : null;
  return (
    <>
      <SectionHead title="Recently deleted businesses and properties" aside={rows.length} />
      <LocalPages rows={rows} keepScroll>{(page) => (
        <Card>
          {page.map((r) => (
            <View key={r.id} style={{ padding: 16, gap: 6 }}>
              <Body>{`${KIND_WORD[r.target_type] || "Record"}: ${r.name}`}</Body>
              <Meta>{`Deleted ${formatDate(r.deleted_at)}. ${daysToRestore(r.restorable_until)} days left to bring it back.`}</Meta>
              <PrimaryButton label="Restore" onPress={() => setAsking(r)} />
            </View>
          ))}
        </Card>
      )}</LocalPages>
      <ReasonSheet open={Boolean(asking)} title="Bring it back?" intro={asking?.name} prompt="Note (optional)" required={false} submitLabel="Restore"
        onClose={() => setAsking(null)}
        onSubmit={async () => {
          if (!asking) return;
          try {
            await call(`/places/deleted/${asking.id}/restore/`, { method: "POST", body: "{}" });
            toast("Restored");
          } catch (err) {
            toast(errorText(err));
          }
          setAsking(null);
          await reload();
          onChanged?.();
        }} />
    </>
  );
}
