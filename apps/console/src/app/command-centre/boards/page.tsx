"use client";

/**
 * Boards (Batch 15, G3 and G4): make, arrange and share your boards.
 *
 * - Widgets come from the catalogue, which only offers what you may use.
 * - Move earlier / later and Size are buttons, not dragging, so they work by keyboard and screen reader
 *   (decision 13.1, WCAG 2.2 AA).
 * - Sharing a board lets a family member read it. Every figure is worked out from their own access, and
 *   anything they can't see shows "Not available to you". Only you can change it.
 */
import { Chart } from "@/components/charts/Chart";
import { useCallback, useEffect, useState } from "react";
import { api, apiPost, errorMessage } from "@/lib/useApi";
import { getFamilyGroupId } from "@/lib/session";
import { PageHeader } from "@/components/ui/PageHeader";
import { Button } from "@/components/ui/Button";
import { ErrorText } from "@/components/ui/ErrorText";
import { Notice } from "@/components/ui/Notice";
import { RecordList } from "@/components/ui/RecordList";
import { PersonPicker } from "@/components/ui/PersonPicker";
import { askConfirm, askForm, askText } from "@/components/ui/ask";
import { text, type FieldSpec } from "@/components/ui/FormDialog";
import { labelFor } from "@/lib/format";

type WidgetDef = {
  code: string;
  title: string;
  description: string;
  min_width: number;
  max_width: number;
  config_schema: Record<string, string>;
};
type Placement = {
  id: string;
  widget: WidgetDef;
  title_override: string;
  position_x: number;
  position_y: number;
  width: number;
  height: number;
  config: Record<string, string>;
};
type Board = { id: string; title: string; is_default: boolean; is_owner?: boolean; owner?: string; widgets: Placement[]; layout?: { home?: boolean } };
type Figure = {
  label?: string; value?: unknown; status?: string; note?: string;
  // D19 datasets also send their rows and chart form, drawn small here.
  rows?: { label: string; value: number | null; suppressed?: boolean }[]; chart?: string; unit?: string; summable?: boolean; tone?: string;
  provenance?: { kind?: string; suppressed_groups?: number };
};
type Share = { username: string; name: string };
type Choice = { id: string; title?: string; name?: string };

/** Widths on the 12-column grid, kept within each widget's own limits. */
const SIZES = [
  { id: "S", label: "Small", width: 3 },
  { id: "M", label: "Medium", width: 6 },
  { id: "L", label: "Large", width: 12 },
];
const clamp = (w: number, def: WidgetDef) => Math.max(def.min_width || 1, Math.min(def.max_width || 12, w));
/** Widgets in reading order: the order the editor moves them in. */
const ordered = (b: Board | null) => [...(b?.widgets || [])].sort((x, y) => x.position_y - y.position_y || x.position_x - y.position_x);

export default function BoardsPage() {
  const [boards, setBoards] = useState<Board[]>([]);
  const [selected, setSelected] = useState<Board | null>(null);
  const [figures, setFigures] = useState<Record<string, Figure>>({});
  const [catalog, setCatalog] = useState<WidgetDef[]>([]);
  const [shares, setShares] = useState<Share[]>([]);
  const [shareWith, setShareWith] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadBoards = useCallback(async () => {
    const mine = await api<Board[]>("/dashboards/");
    setBoards(mine.filter((b) => !b.layout?.home));
    return mine;
  }, []);

  const open = useCallback(async (id: string) => {
    setError(null);
    try {
      const board = await api<Board>(`/dashboards/${id}/`);
      setSelected(board);
      const [list, entries] = await Promise.all([
        api<Share[]>(`/dashboards/${id}/shares/`).catch(() => [] as Share[]),
        Promise.all(board.widgets.map(async (p) => {
          try {
            return [p.id, (await api<{ data: Figure }>(`/dashboards/${id}/widgets/${p.id}/data/`)).data] as const;
          } catch (err) {
            return [p.id, { status: "failed", note: errorMessage(err) }] as const;
          }
        })),
      ]);
      setShares(list);
      setFigures(Object.fromEntries(entries));
    } catch (err) {
      setError(errorMessage(err));
    }
  }, []);

  useEffect(() => {
    let live = true;
    Promise.all([loadBoards(), api<WidgetDef[]>("/dashboards/widgets/catalog/")])
      .then(([, cat]) => { if (live) setCatalog(cat); })
      .catch((err) => live && setError(errorMessage(err)));
    return () => { live = false; };
  }, [loadBoards]);

  /** Run a change, then show the board as the server now has it. */
  async function change(run: () => Promise<unknown>, done?: string) {
    if (!selected) return;
    setError(null);
    try {
      await run();
      if (done) setNotice(done);
      await loadBoards();
      await open(selected.id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function newBoard() {
    const title = await askText("Board name", { title: "New board" });
    if (!title?.trim()) return;
    try {
      const board = await apiPost<Board>("/dashboards/", { title: title.trim(), family_group_id: getFamilyGroupId() });
      await loadBoards();
      await open(board.id);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function rename() {
    if (!selected) return;
    const title = await askText("Board name", { title: "Rename board", defaultValue: selected.title });
    if (!title?.trim() || title.trim() === selected.title) return;
    await change(() => apiPost(`/dashboards/${selected.id}/`, { title: title.trim() }, "PATCH"), "Renamed.");
  }

  async function remove() {
    if (!selected) return;
    const ok = await askConfirm(`Delete "${selected.title}"? Anyone it's shared with loses it too.`, { title: "Delete board", confirmLabel: "Delete", destructive: true });
    if (!ok) return;
    try {
      await apiPost(`/dashboards/${selected.id}/`, undefined, "DELETE");
      setSelected(null);
      setNotice("Board deleted.");
      await loadBoards();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  /** Fields for a widget's settings: its title, and each key its definition asks for. */
  async function settingsFields(def: WidgetDef, current?: Placement): Promise<FieldSpec[]> {
    const fields: FieldSpec[] = [{ name: "title_override", label: "Title on the board", type: "text", defaultValue: current?.title_override || "", placeholder: def.title }];
    for (const key of Object.keys(def.config_schema || {})) {
      const source = key === "report_id" ? "/analytics/reports/" : key === "kpi_id" ? "/analytics/kpis/" : null;
      if (source) {
        const rows = await api<Choice[] | { results: Choice[] }>(source).catch(() => [] as Choice[]);
        const list = Array.isArray(rows) ? rows : rows.results || [];
        fields.push({ name: key, label: key === "report_id" ? "Report" : "KPI", type: "select", required: true, defaultValue: current?.config?.[key] || "",
          options: list.map((r) => ({ value: r.id, label: r.title || r.name || r.id })) });
      } else {
        fields.push({ name: key, label: labelFor(key), type: "text", defaultValue: current?.config?.[key] || "" });
      }
    }
    return fields;
  }

  function configFrom(def: WidgetDef, values: Record<string, unknown>) {
    return Object.fromEntries(Object.keys(def.config_schema || {}).map((k) => [k, text(values as never, k)]));
  }

  async function addWidget(code: string) {
    const def = catalog.find((w) => w.code === code);
    if (!def || !selected) return;
    const fields = await settingsFields(def);
    const next = ordered(selected).length;
    if (fields.length === 1) {
      await change(() => apiPost(`/dashboards/${selected.id}/widgets/`, { widget_code: code, position_y: next }), `${def.title} added.`);
      return;
    }
    const added = await askForm({
      title: `Add ${def.title}`,
      fields,
      submitLabel: "Add",
      onSubmit: async (values) => {
        await apiPost(`/dashboards/${selected.id}/widgets/`, { widget_code: code, position_y: next, config: configFrom(def, values) });
        const title = text(values, "title_override");
        if (title) {
          const board = await api<Board>(`/dashboards/${selected.id}/`);
          const last = ordered(board).at(-1);
          if (last) await apiPost(`/dashboards/${selected.id}/widgets/${last.id}/`, { ...place(last), title_override: title }, "PATCH");
        }
      },
    });
    if (added) await change(async () => undefined, `${def.title} added.`);
  }

  const place = (p: Placement) => ({ position_x: p.position_x, position_y: p.position_y, width: p.width, height: p.height });

  async function move(index: number, by: -1 | 1) {
    if (!selected) return;
    const list = ordered(selected);
    const other = index + by;
    if (other < 0 || other >= list.length) return;
    [list[index], list[other]] = [list[other], list[index]];
    // Each widget gets its row in the new order, so the order is unambiguous.
    await change(() => Promise.all(list.map((p, i) =>
      p.position_y === i && p.position_x === 0 ? null : apiPost(`/dashboards/${selected.id}/widgets/${p.id}/`, { ...place(p), position_x: 0, position_y: i }, "PATCH"),
    )), by < 0 ? "Moved earlier." : "Moved later.");
  }

  async function resize(p: Placement, width: number) {
    if (!selected) return;
    await change(() => apiPost(`/dashboards/${selected.id}/widgets/${p.id}/`, { ...place(p), width: clamp(width, p.widget) }, "PATCH"));
  }

  async function configure(p: Placement) {
    if (!selected) return;
    const fields = await settingsFields(p.widget, p);
    const ok = await askForm({
      title: `Configure ${p.title_override || p.widget.title}`,
      fields,
      submitLabel: "Save",
      onSubmit: (values) => apiPost(`/dashboards/${selected.id}/widgets/${p.id}/`, {
        ...place(p), title_override: text(values, "title_override"),
        ...(Object.keys(p.widget.config_schema || {}).length ? { config: configFrom(p.widget, values) } : {}),
      }, "PATCH"),
    });
    if (ok) await change(async () => undefined, "Saved.");
  }

  async function removeWidget(p: Placement) {
    if (!selected) return;
    const ok = await askConfirm(`Take "${p.title_override || p.widget.title}" off this board?`, { title: "Remove widget", confirmLabel: "Remove", destructive: true });
    if (ok) await change(() => apiPost(`/dashboards/${selected.id}/widgets/${p.id}/`, undefined, "DELETE"), "Removed.");
  }

  async function share() {
    if (!selected || !shareWith) return;
    await change(() => apiPost(`/dashboards/${selected.id}/shares/`, { username: shareWith }), "Shared. They'll see it with figures from their own access.");
    setShareWith("");
  }

  async function unshare(s: Share) {
    if (!selected) return;
    await change(() => apiPost(`/dashboards/${selected.id}/shares/?username=${encodeURIComponent(s.username)}`, undefined, "DELETE"), `${s.name} no longer has this board.`);
  }

  const widgets = ordered(selected);

  return (
    <div className="boards-page">
      <PageHeader
        title="Boards"
        intro="Arrange your boards and share them with family members."
        action={<Button type="button" onClick={() => void newBoard()}>New board</Button>}
        note="Each figure counts only what the person looking may see. People you share with can read a board, never change it."
      />
      {error ? <ErrorText>{error}</ErrorText> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}
      <div className="boards-layout">
        <RecordList
          label="Your boards"
          items={boards.map((b) => ({ id: b.id, title: b.title, aside: b.is_default ? "Default" : undefined }))}
          selectedId={selected?.id}
          onOpen={(id) => void open(id)}
          empty="No boards yet. Make one with New board."
        />
        {selected ? (
          <section className="board-editor" aria-label={`Edit ${selected.title}`}>
            <div className="section-head">
              <h2>{selected.title}</h2>
              <div className="board-actions">
                <Button type="button" variant="secondary" size="small" onClick={() => void rename()}>Rename</Button>
                <Button type="button" variant="secondary" size="small" disabled={selected.is_default}
                  onClick={() => void change(() => apiPost(`/dashboards/${selected.id}/`, { is_default: true }, "PATCH"), "This is now your default board.")}>
                  {selected.is_default ? "Default board" : "Make default"}
                </Button>
                <Button type="button" variant="destructive" size="small" onClick={() => void remove()}>Delete</Button>
              </div>
            </div>

            <label className="ui-field board-add">
              Add a widget
              <select value="" onChange={(e) => e.target.value && void addWidget(e.target.value)}>
                <option value="">Choose from what you may use…</option>
                {catalog.map((w) => <option key={w.code} value={w.code}>{w.title}</option>)}
              </select>
            </label>

            {widgets.length ? (
              <ol className="board-grid">
                {widgets.map((p, i) => {
                  const fig = figures[p.id];
                  const title = p.title_override || p.widget.title;
                  return (
                    <li key={p.id} className="board-card" style={{ gridColumn: `span ${Math.min(12, p.width)}` }}>
                      <div className="board-card-head">
                        <h3>{title}</h3>
                        <span className="muted small">{SIZES.find((s) => s.width === p.width)?.label || `${p.width} of 12 wide`}</span>
                      </div>
                      {fig?.chart && fig.rows?.some((r) => !r.suppressed && r.value !== null) && fig.status !== "not_available" && fig.status !== "failed" ? (
                        <div style={{ margin: "8px 0" }}>
                          <Chart compact chart={fig.chart} rows={fig.rows} unit={fig.unit || ""} summable={fig.summable}
                            estimate={fig.provenance?.kind === "estimate"} title={title}
                            partial={(fig.provenance?.suppressed_groups ?? 0) > 0} tone={fig.tone} />
                        </div>
                      ) : (
                        <p className="board-value num">
                          {fig?.status === "not_available" ? <span className="muted">Not available to you</span>
                            : fig?.status === "failed" ? <span className="muted">Couldn&apos;t load</span>
                            : String(fig?.value ?? "-")}
                        </p>
                      )}
                      {fig?.label && fig.label !== title ? <p className="muted small">{labelFor(fig.label)}</p> : null}
                      <div className="board-card-actions" role="group" aria-label={`Arrange ${title}`}>
                        <Button type="button" variant="secondary" size="small" disabled={i === 0} onClick={() => void move(i, -1)} aria-label={`Move ${title} earlier`}>Earlier</Button>
                        <Button type="button" variant="secondary" size="small" disabled={i === widgets.length - 1} onClick={() => void move(i, 1)} aria-label={`Move ${title} later`}>Later</Button>
                        {SIZES.map((s) => {
                          const w = clamp(s.width, p.widget);
                          return (
                            <Button key={s.id} type="button" variant="secondary" size="small" aria-pressed={p.width === w}
                              disabled={p.width === w} onClick={() => void resize(p, w)} aria-label={`${s.label} ${title}`}>{s.id}</Button>
                          );
                        })}
                        <Button type="button" variant="secondary" size="small" onClick={() => void configure(p)}>Configure</Button>
                        <Button type="button" variant="secondary" size="small" onClick={() => void removeWidget(p)}>Remove</Button>
                      </div>
                    </li>
                  );
                })}
              </ol>
            ) : <p className="empty-line">No widgets yet. Add one above.</p>}

            <section className="board-share" aria-labelledby="share-title">
              <h3 id="share-title">Shared with</h3>
              <p className="muted small">They can read this board, with figures from their own access. They can&apos;t change it.</p>
              {shares.length ? (
                <ul className="board-share-list">
                  {shares.map((s) => (
                    <li key={s.username}>
                      <span>{s.name}</span>
                      <Button type="button" variant="secondary" size="small" onClick={() => void unshare(s)}>Stop sharing</Button>
                    </li>
                  ))}
                </ul>
              ) : <p className="empty-line">Not shared with anyone.</p>}
              <div className="filters">
                <PersonPicker label="Share with" value={shareWith} onChange={setShareWith} exclude={shares.map((s) => s.username)} />
                <Button type="button" disabled={!shareWith} onClick={() => void share()}>Share</Button>
              </div>
            </section>
          </section>
        ) : <p className="empty-line">Choose a board to arrange it.</p>}
      </div>
    </div>
  );
}
