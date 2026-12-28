"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { X } from "lucide-react";
import { DEPARTMENT_ROUTES } from "@/components/shell/navigation";
import { api, apiPost, errorMessage, isForbidden } from "@/lib/useApi";
import { formatRelative } from "@/lib/format";

type Target = { kind: string; id: string; at?: string };
type Suggestion = { key: string; kind: string; tone: "danger" | "warning" | "success" | "neutral"; title: string; why: string; open: Target };
type Figure = { title: string; status: string; total: number | string | null; unit: string; kind: string };
type Widget = {
  id: string;
  kind: "report" | "kpi";
  item_id: string;
  data: {
    label: string; status: string; value?: number | null; ran_at?: string | null; figures?: Figure[];
    target?: string; direction?: string; unit?: string;
  };
};

/** Where a suggestion leads in the console. */
function href(t: Target): string {
  if (t.kind === "task") return `/command-centre/tasks?id=${t.id}`;
  if (t.kind === "approval") return `/command-centre/approvals?id=${t.id}`;
  if (t.kind === "event") {
    const q = new URLSearchParams({ id: t.id });
    if (t.at) q.set("occurrence", t.at);
    return `/command-centre/calendar?${q.toString()}`;
  }
  if (t.kind === "property") return DEPARTMENT_ROUTES.D05;
  if (t.kind === "business") return DEPARTMENT_ROUTES.D06;
  if (t.kind === "area" && t.id === "welfare") return "/command-centre/welfare";
  return DEPARTMENT_ROUTES.D19;
}

function num(v: number | string | null | undefined) {
  if (v === null || v === undefined || v === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n.toLocaleString("en-GB", { maximumFractionDigits: 2 }) : String(v);
}

/** D19's figures in one line. Nothing is worked out here. */
function summary(w: Widget) {
  const d = w.data;
  if (w.kind === "kpi") {
    if (d.status === "met" || d.status === "missed") {
      return `${num(d.value)}${d.unit ? ` ${d.unit}` : ""}, target ${d.direction === "at_most" ? "at most" : "at least"} ${num(d.target)} · ${d.status === "met" ? "On target" : "Off target"}`;
    }
    return d.status === "failed" ? "Couldn't be worked out this time" : "Not enough to judge yet";
  }
  if (d.status === "not_run") return "Not run yet";
  const shown = (d.figures || []).filter((f) => f.status === "ok" && num(f.total) !== null);
  const line = shown.slice(0, 3).map((f) => `${f.title}: ${num(f.total)}${f.unit ? ` ${f.unit}` : ""}${f.kind === "estimate" ? " (estimate)" : ""}`).join(" · ");
  return [line, d.ran_at ? `Run ${formatRelative(d.ran_at)}` : ""].filter(Boolean).join(" · ") || "Open to see the figures";
}

/** Batch 14: plain-rule suggestions, each with why it's shown. Dismiss hides one until its record changes. */
export function ForYou() {
  const [rows, setRows] = useState<Suggestion[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      setRows(await api<Suggestion[]>("/dashboards/home/suggestions/"));
    } catch (failure) {
      if (!isForbidden(failure)) setError(errorMessage(failure));
      setRows([]);
    }
  }, []);
  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  async function dismiss(s: Suggestion) {
    setRows((current) => (current || []).filter((r) => r.key !== s.key));
    try {
      await apiPost("/dashboards/home/suggestions/dismiss/", { key: s.key });
    } catch (failure) {
      setError(errorMessage(failure));
      void load();
    }
  }

  if (!rows?.length && !error) return null;
  return (
    <section className="home-section">
      <div className="section-head"><h2>For you{rows?.length ? <span className="section-count num">{rows.length}</span> : null}</h2></div>
      {error ? <p className="ui-error" role="alert">{error}</p> : null}
      <ul className="suggestions">
        {(rows || []).map((s) => (
          <li key={s.key} className={`suggestion tone-${s.tone}`}>
            <Link href={href(s.open)} className="suggestion-body">
              <span className="suggestion-title">{s.title}</span>
              <span className="suggestion-why">{s.why}</span>
            </Link>
            <button type="button" className="suggestion-dismiss" aria-label={`Dismiss: ${s.title}`} title="Dismiss" onClick={() => void dismiss(s)}>
              <X size={16} aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Batch 14: your saved reports and targets on Home, put there from Analytics. */
export function YourReports() {
  const [rows, setRows] = useState<Widget[]>([]);
  useEffect(() => {
    api<Widget[]>("/dashboards/home/widgets/").then(setRows).catch(() => setRows([]));
  }, []);
  if (!rows.length) return null;
  return (
    <section className="card">
      <div className="section-head">
        <h2>Your reports<span className="section-count num">{rows.length}</span></h2>
        <Link href={DEPARTMENT_ROUTES.D19} className="section-link">Analytics</Link>
      </div>
      <ol className="timeline">
        {rows.map((w) => (
          <li key={w.id} className="timeline-item">
            <Link href={DEPARTMENT_ROUTES.D19} className="timeline-body">
              <span className="timeline-title">{w.data.label}</span>
              <span className="timeline-meta">{summary(w)}</span>
            </Link>
          </li>
        ))}
      </ol>
    </section>
  );
}
