"use client";

/**
 * D19 Analytics. Dataset charts, plus private reports, history and targets.
 * Every figure is computed for you from records you're allowed to see, says
 * when and how, and hides groups small enough to identify someone. Charts use
 * one validated series colour on the app's dark panel.
 */
import { PageHeader } from "@/components/ui/PageHeader";
import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { ReportsPanel } from "./reports";
import { formatTime } from "@/lib/format";
import { Chart } from "@/components/charts/Chart";
import { Part, Split } from "@/components/ui/Split";

type Source = {
  code: string;
  department: string;
  title: string;
  description: string;
  chart: string;
  enabled: boolean;
  sensitive: boolean;
  min_group_size: number | null;
  scope: string | null;
  kind: string;
};
type Row = { label: string; value: number | null; suppressed: boolean };
type Dataset = {
  source: string;
  title: string;
  description: string;
  unit: string;
  chart: string;
  summable?: boolean;
  tone?: string;
  status: "ok" | "partial" | "failed";
  rows: Row[];
  total: number | null;
  provenance: {
    method: string;
    definition_version: number;
    records_considered: number;
    suppressed_groups: number;
    min_group_size: number | null;
    generated_at: string;
    error: string | null;
    kind?: string;
    assumptions?: string[];
  };
};

function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}

export default function AnalyticsPage() {
  const [sources, setSources] = useState<Source[]>([]);
  const [canAdmin, setCanAdmin] = useState(false);
  const [datasets, setDatasets] = useState<Record<string, Dataset | string>>({});
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const r = await apiFetch<{ can_administer: boolean; sources: Source[] }>("/analytics/sources/", ctx());
      setSources(r.sources);
      setCanAdmin(r.can_administer);
      const entries = await Promise.all(
        r.sources
          .filter((s) => s.enabled && !s.scope)
          .map(async (s) => {
            try {
              return [s.code, await apiFetch<Dataset>(`/analytics/datasets/${s.code}/`, ctx())] as const;
            } catch (err) {
              return [s.code, err instanceof Error ? err.message : "Could not load"] as const;
            }
          }),
      );
      setDatasets(Object.fromEntries(entries));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load analytics");
    }
  }, []);

  useEffect(() => {
    if (getToken()) void Promise.resolve().then(load);
  }, [load]);

  async function toggle(code: string, enabled: boolean) {
    try {
      await apiFetch(`/analytics/sources/${code}/`, { method: "PATCH", ...ctx(), body: JSON.stringify({ enabled }) });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not change it");
    }
  }

  return (
    <div>
      <PageHeader
        title="Analytics"
        intro="Summaries across the family, counted only from records you can see."
        note="Two people can see different numbers. Groups too small to keep someone anonymous are hidden. These are summaries, not the records themselves."
      />
      {error ? <p className="notice notice-error" role="alert">{error}</p> : null}

      <Split label="Analytics" kind="pill" param="tab">
        <Part label="Charts">
          <div className="chart-grid">
            {sources
              .filter((s) => s.enabled && !s.scope)
              .map((s) => {
                const d = datasets[s.code];
                return (
                  <section key={s.code} className="chart-card">
                    <h2 className="chart-title">{s.title}</h2>
                    {d === undefined ? (
                      <p className="muted">Loading…</p>
                    ) : typeof d === "string" ? (
                      <p style={{ color: "var(--danger)" }}>{d}</p>
                    ) : (
                      <DatasetView d={d} />
                    )}
                  </section>
                );
              })}
          </div>
        </Part>

        <Part label="Fund reports">
          <FundReports sources={sources.filter((s) => s.enabled && s.scope === "book")} />
        </Part>
        <Part label="Records to tidy">
          <DataQuality />
        </Part>
        <Part label="Reports">
          <div className="property-module analytics-reports"><ReportsPanel /></div>
        </Part>
        {canAdmin ? (
          <Part label="Data sources">
            <section className="section-card analytics-sources">
              <h2>Data sources</h2>
              <p className="muted">Switching a source on lets members see their own figures from it; it gives you no one else’s data.</p>
              <ul className="list">
                {sources.map((s) => (
                  <li key={s.code}>
                    <label>
                      <input type="checkbox" checked={s.enabled} onChange={(e) => void toggle(s.code, e.target.checked)} /> {s.title}
                    </label>
                    <span className="muted">
                      {" "}
                      · {s.department}
                      {s.sensitive ? " · sensitive" : ""}
                      {s.min_group_size ? ` · hides groups under ${s.min_group_size}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          </Part>
        ) : null}
      </Split>
    </div>
  );
}

/** D19 Phase 3: a family fund's own reports. The console sees family and purpose funds only, never personal money. */
function FundReports({ sources }: { sources: Source[] }) {
  const [funds, setFunds] = useState<{ id: string; name: string; entity_type: string; primary_currency: string }[]>([]);
  const [fund, setFund] = useState("");
  const [data, setData] = useState<Record<string, Dataset | string>>({});

  useEffect(() => {
    apiFetch<{ id: string; name: string; entity_type: string; primary_currency: string }[]>("/finance/entities/", ctx())
      .then((rows) => setFunds(rows.filter((r) => ["family_fund", "purpose_fund"].includes(r.entity_type))))
      .catch(() => setFunds([]));
  }, []);

  useEffect(() => {
    if (!fund) return;
    setData({});
    void Promise.all(sources.map(async (s) => {
      try {
        return [s.code, await apiFetch<Dataset>(`/analytics/datasets/${s.code}/?book=${fund}`, ctx())] as const;
      } catch (err) {
        return [s.code, err instanceof Error ? err.message : "Could not load"] as const;
      }
    })).then((entries) => setData(Object.fromEntries(entries)));
  }, [fund, sources]);

  if (!sources.length || !funds.length) return null;
  return (
    <section className="section-card" aria-label="Family fund reports">
      <h2>Family fund reports</h2>
      <p className="muted">Money in and out, balance, contributions, loans and a 3-month estimate for one fund.</p>
      <label style={{ display: "grid", gap: 4, maxWidth: 360 }}>
        <span>Fund</span>
        <select value={fund} onChange={(e) => setFund(e.target.value)}>
          <option value="">Choose a fund</option>
          {funds.map((f) => <option key={f.id} value={f.id}>{f.name} ({f.primary_currency})</option>)}
        </select>
      </label>
      {fund ? (
        <div className="chart-grid" style={{ marginTop: 16 }}>
          {sources.map((s) => {
            const d = data[s.code];
            return (
              <section key={s.code} className="chart-card">
                <h3 className="chart-title">{s.title}</h3>
                {d === undefined ? <p className="muted">Loading…</p> : typeof d === "string" ? <p style={{ color: "var(--danger)" }}>{d}</p> : <DatasetView d={d} />}
              </section>
            );
          })}
        </div>
      ) : null}
    </section>
  );
}

/** D19 Phase 4: gaps in the records, counted for the areas you manage. */
function DataQuality() {
  const [checks, setChecks] = useState<{ area: string; check: string; count: number }[] | null>(null);
  useEffect(() => {
    apiFetch<{ area: string; check: string; count: number }[]>("/analytics/quality/", ctx()).then(setChecks).catch(() => setChecks([]));
  }, []);
  if (!checks?.length) return null;
  return (
    <section className="section-card" aria-label="Records to tidy">
      <h2>Records to tidy</h2>
      <p className="muted">For the areas you manage. Counts only.</p>
      <ul className="list">
        {checks.map((c) => (
          <li key={`${c.area}-${c.check}`}>
            <span>{c.check}</span>
            <span className="muted"> · {c.area} · {c.count === 0 ? "none" : c.count}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function DatasetView({ d }: { d: Dataset }) {
  if (d.status === "failed") {
    // A failed source is never shown as zero (D19 rule 18).
    return <p style={{ color: "var(--danger)" }}>This figure couldn’t be calculated just now ({d.provenance.error}).</p>;
  }
  // Hidden groups never reach the browser, not even their names; only the count does.
  const shown = d.rows.filter((r) => !r.suppressed);
  const hidden = d.provenance.suppressed_groups;
  const estimate = d.provenance.kind === "estimate";
  return (
    <div>
      {estimate ? (
        <p style={{ margin: "0 0 8px" }}>
          <span className="badge">Estimate</span>{" "}
          <span className="muted">{(d.provenance.assumptions || []).join(" ")}</span>
        </p>
      ) : null}
      {shown.length === 0 ? (
        <p className="muted">{hidden ? "Every group here is too small to show." : "Nothing to show yet."}</p>
      ) : (
        <Chart chart={d.chart} rows={shown} unit={d.unit} summable={d.summable} estimate={estimate} title={d.title} partial={hidden > 0} tone={d.tone} />
      )}
      {hidden ? (
        <p className="muted" style={{ fontSize: 13 }}>
          {hidden} group{hidden > 1 ? "s" : ""} hidden because {hidden > 1 ? "each has" : "it has"} fewer than{" "}
          {d.provenance.min_group_size} people. The total is hidden too.
        </p>
      ) : d.total !== null && !["kpi", "donut", "meter", "tiles"].includes(d.chart) ? (
        <p className="muted" style={{ fontSize: 13 }}>
          Total: {Number(d.total).toLocaleString("en-GB", { minimumFractionDigits: d.unit === "amount" ? 2 : 0, maximumFractionDigits: 2 })}{d.unit && d.unit !== "amount" ? ` ${d.unit}` : ""}
        </p>
      ) : null}
      <p className="muted" style={{ fontSize: 12, margin: "6px 0 0" }} title={d.provenance.method}>
        As of {formatTime(d.provenance.generated_at)} · from {d.provenance.records_considered} record
        {d.provenance.records_considered === 1 ? "" : "s"} you can see · v{d.provenance.definition_version} · how?
      </p>
    </div>
  );
}
