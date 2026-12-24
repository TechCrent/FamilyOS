"use client";

/** Circle → Shared with the circle: everything currently shared with wider-family people, by kind. */
import { useCallback, useEffect, useState } from "react";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { text } from "@/components/ui/FormDialog";
import { LoadState } from "@/components/ui/LoadState";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { formatDate } from "@/lib/format";
import { circle, type Share } from "./lib";

type Row = Share & { person: { account_id: string; name: string } };

const KIND_LABEL: Record<string, string> = { business: "Business", fund: "Fund" };

export function SharedList({ kinds, title, intro, after }: { kinds?: string[]; title?: string; intro?: string; after?: React.ReactNode } = {}) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => circle<Row[]>("/shared/").then(setRows).catch((e: Error) => setError(e.message)), []);
  useEffect(() => {
    void load();
  }, [load]);
  const shown = (rows || []).filter((r) => !kinds || kinds.includes(r.kind));

  function takeBack(r: Row) {
    void askForm({
      title: `Take back ${r.name}`,
      intro: `${r.person.name} stops seeing it straight away.`,
      submitLabel: "Take it back",
      destructive: true,
      fields: [{ name: "reason", label: "Why", type: "textarea", required: true }],
      onSubmit: async (v) => {
        await circle(`/shared/${r.kind}/${r.id}/?reason=${encodeURIComponent(text(v, "reason"))}`, "DELETE");
        await load();
      },
    });
  }

  return (
    <div>
      <PageHeader title={title || "Shared with the circle"} intro={intro || "Everything the family currently shares with wider-family people: businesses and funds."} />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {!rows ? <LoadState label="Loading" /> : !shown.length ? <p className="empty-line">Nothing is shared with the circle.</p> : (
        <table className="ui-table">
          <thead><tr><th>What</th><th>With</th><th>Access</th><th>Until</th><th>Shared by</th><th /></tr></thead>
          <tbody>
            {shown.map((r) => (
              <tr key={`${r.kind}-${r.id}`}>
                <td>{KIND_LABEL[r.kind] || r.kind}: <strong>{r.name}</strong>{r.purpose ? <div className="muted small">{r.purpose}</div> : null}</td>
                <td>{r.person.name}</td>
                <td>{r.access}</td>
                <td>{r.until ? formatDate(r.until) : <span className="muted">No end date</span>}</td>
                <td>{r.shared_by || <span className="muted">-</span>}</td>
                <td><Button type="button" size="small" variant="quiet" onClick={() => takeBack(r)}>Take back</Button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {after}
    </div>
  );
}
