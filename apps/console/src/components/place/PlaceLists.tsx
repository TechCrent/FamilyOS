"use client";

/**
 * "Recently deleted" for businesses and properties (next to the one for money).
 */
import React from "react";
import { askConfirm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { Pager, useLocalPages } from "@/components/ui/Pager";
import { formatDate } from "@/lib/format";
import { daysToRestore, type DeletedRow } from "@/lib/place";
import { places } from "./PlaceKit";

const KIND_WORD: Record<string, string> = { business: "Business", property: "Property", deal: "Deal", investment: "Investment" };
const msg = (e: unknown) => (e instanceof Error ? e.message : "Could not do that.");

/** A list from the places endpoints. A server without them has none: the list is empty, not an error. */
function usePlaceList<T>(path: string) {
  const [rows, setRows] = React.useState<T[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const reload = React.useCallback(() => places<T[] | { results?: T[] }>(path)
    .then((out) => { setRows(Array.isArray(out) ? out : out.results || []); setError(null); })
    .catch((err: Error & { status?: number }) => { setRows([]); setError(err.status === 404 || err.status === 403 ? null : msg(err)); }), [path]);
  React.useEffect(() => { void reload(); }, [reload]);
  return { rows, error, reload };
}

/** What can still be restored: family ones by the asker or the console, private ones never shown here. */
export function DeletedPlaces({ onChanged }: { onChanged?: () => void }) {
  const { rows, error, reload } = usePlaceList<DeletedRow>("/deleted/");
  const view = useLocalPages(rows);
  async function restore(r: DeletedRow) {
    if (!(await askConfirm(r.name, { title: "Bring it back?", confirmLabel: "Restore" }))) return;
    try {
      await places(`/deleted/${r.id}/restore/`, "POST", {});
    } catch (err) {
      await askConfirm(msg(err), { title: "Could not restore it", confirmLabel: "OK" });
    }
    await reload();
    onChanged?.();
  }
  if (!rows.length) return error ? <p className="muted" role="alert">{error}</p> : null;
  return (
    <section aria-label="Recently deleted businesses and properties" style={{ marginTop: 16 }}>
      <h3>Recently deleted businesses and properties</h3>
      {view.results.map((r) => (
        <div key={r.id} className="row" style={{ padding: "8px 0", borderTop: "1px solid var(--line)" }}>
          <div><strong>{`${KIND_WORD[r.target_type] || "Record"}: ${r.name}`}</strong></div>
          <div className="muted small">{`Deleted ${formatDate(r.deleted_at)}. ${daysToRestore(r.restorable_until)} days left to bring it back.`}</div>
          <div className="cluster"><Button type="button" size="small" onClick={() => void restore(r)}>Restore</Button></div>
        </div>
      ))}
      <Pager page={view} onChange={view.setPage} label="Deleted pages" />
    </section>
  );
}
