"use client";

/**
 * Private reports and KPIs (D19 phase 2). A report stores source codes, not rows.
 * Running it recalculates each source for the signed-in member. Past runs keep
 * the title and definition versions from when they were made.
 */
import { Chart } from "@/components/charts/Chart";
import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { formatDateTime } from "@/lib/format";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { useRouter } from "next/navigation";
import { AssistantAnswer, AssistantTag, useAssistantStatus, type AnswerPart } from "@/components/AssistantAnswer";
import { Part, Split } from "@/components/ui/Split";


type Source = { code: string; title: string; enabled: boolean; sensitive: boolean; min_group_size: number | null };
type Template = { code: string; title: string; description: string; source_codes: string[] };
type ReportDef = { id: string; title: string; description: string; source_codes: string[] };
type Row = { label: string; value: number | null; suppressed: boolean };
type SourceResult = {
  source: string;
  title: string;
  unit: string;
  chart: string;
  summable?: boolean;
  tone?: string;
  kind?: string;
  status: "ok" | "failed" | "skipped";
  rows: Row[];
  error: string | null;
  records_considered: number;
  suppressed_groups: number;
  total: number | null;
  definition_version: number | null;
};
type ReportRun = {
  id: string;
  definition_id: string | null;
  status: "ok" | "partial" | "failed";
  created_at: string;
  snapshot: { title: string; source_codes: string[]; definition_versions: Record<string, number | null> };
  results: SourceResult[];
  notice: string;
};
type Kpi = {
  id: string;
  title: string;
  source_code: string;
  target: string;
  direction: "at_least" | "at_most";
  unit: string;
};
type KpiResult = {
  status: "met" | "missed" | "failed" | "unavailable";
  value: number | null;
  target: string;
  direction: "at_least" | "at_most";
  unit: string;
  met: boolean | null;
  decides: boolean;
  error: string | null;
  suppressed_groups: number;
  definition_version: number | null;
  records_considered: number;
  notice: string;
  kind: string;
};

function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}

export function ReportsPanel() {
  const [templates, setTemplates] = useState<Template[]>([]);
  const [sources, setSources] = useState<Source[]>([]);
  const [reports, setReports] = useState<ReportDef[]>([]);
  const [kpis, setKpis] = useState<Kpi[]>([]);
  const [shown, setShown] = useState<Record<string, ReportRun>>({});
  const [history, setHistory] = useState<Record<string, ReportRun[]>>({});
  const [judged, setJudged] = useState<Record<string, KpiResult>>({});
  const [title, setTitle] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [kpiForm, setKpiForm] = useState({ title: "", source_code: "", target: "", direction: "at_least" as "at_least" | "at_most", unit: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [onHome, setOnHome] = useState<string[]>([]);

  /** Batch 14: put a report or target on Home, or take it off. Home shows D19's own figures. */
  function homeButton(kind: "report" | "kpi", id: string) {
    const shown = onHome.includes(`${kind}:${id}`);
    return (
      <button className="btn ghost" type="button" disabled={busy === `home-${id}`} onClick={() => void act(`home-${id}`, async () => {
        if (shown) await apiFetch(`/dashboards/home/widgets/?kind=${kind}&id=${id}`, { method: "DELETE", ...ctx() });
        else await apiFetch("/dashboards/home/widgets/", { method: "POST", ...ctx(), body: JSON.stringify({ kind, id }) });
        setOnHome((current) => (shown ? current.filter((k) => k !== `${kind}:${id}`) : [...current, `${kind}:${id}`]));
      })}>
        {shown ? "Take off Home" : "Show on Home"}
      </button>
    );
  }

  const load = useCallback(async () => {
    const [templateRows, catalogue, reportRows, kpiRows, homeRows] = await Promise.all([
      apiFetch<Template[]>("/analytics/templates/", ctx()),
      apiFetch<{ sources: Source[] }>("/analytics/sources/", ctx()),
      apiFetch<ReportDef[]>("/analytics/reports/", ctx()),
      apiFetch<Kpi[]>("/analytics/kpis/", ctx()),
      apiFetch<{ kind: string; item_id: string }[]>("/dashboards/home/widgets/", ctx()).catch(() => []),
    ]);
    setOnHome(homeRows.map((w) => `${w.kind}:${w.item_id}`));
    setTemplates(templateRows);
    setSources(catalogue.sources);
    setReports(reportRows);
    setKpis(kpiRows);
    setKpiForm((form) => ({ ...form, source_code: form.source_code || catalogue.sources[0]?.code || "" }));
  }, []);

  useEffect(() => {
    if (!getToken()) return;
    void Promise.resolve().then(() => {
      load().catch((err) => setError(err instanceof Error ? err.message : "Could not load reports"));
    });
  }, [load]);

  async function act(label: string, work: () => Promise<void>) {
    setBusy(label);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not do that");
    } finally {
      setBusy(null);
    }
  }

  function sourceName(code: string) {
    return sources.find((source) => source.code === code)?.title ?? code;
  }

  return (
    <section aria-label="Reports">
      <p className="muted">
        A report is private to you. It remembers which sources to use, not the rows. When you run it, every figure is
        calculated again from records you are allowed to see. Someone else can build the same report and will get their own
        result. These figures are not the records themselves.
      </p>
      {error ? <p style={{ color: "var(--danger)" }}>{error}</p> : null}

      <Split label="Reports">
        <Part label="Your reports" count={reports.length}>
          {reports.length === 0 ? <p className="muted">No reports yet. Use a template or choose sources above.</p> : null}
          {reports.map((report) => {
            const run = shown[report.id];
            const past = history[report.id];
            return (
              <article key={report.id} className="panel" style={{ marginTop: 16 }}>
                <h3 style={{ marginTop: 0 }}>{report.title}</h3>
                {report.description ? <p className="muted" style={{ marginTop: 0 }}>{report.description}</p> : null}
                <p className="muted" style={{ fontSize: 13 }}>{report.source_codes.map(sourceName).join(" · ")}</p>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                  <button className="btn" type="button" disabled={busy === report.id} onClick={() => void act(report.id, async () => {
                    const next = await apiFetch<ReportRun>(`/analytics/reports/${report.id}/run/`, { method: "POST", ...ctx() });
                    setShown((current) => ({ ...current, [report.id]: next }));
                    setHistory((current) => ({ ...current, [report.id]: [next, ...(current[report.id] ?? []).filter((item) => item.id !== next.id)] }));
                  })}>
                    Run
                  </button>
                  <button className="btn ghost" type="button" disabled={busy === `past-${report.id}`} onClick={() => void act(`past-${report.id}`, async () => {
                    const runs = await apiFetch<ReportRun[]>(`/analytics/reports/${report.id}/runs/`, ctx());
                    setHistory((current) => ({ ...current, [report.id]: runs }));
                  })}>
                    Past runs
                  </button>
                  {homeButton("report", report.id)}
                </div>
                {past ? (
                  <ul className="list" style={{ marginTop: 10 }}>
                    {past.length === 0 ? <li className="muted">No runs yet.</li> : null}
                    {past.map((item) => (
                      <li key={item.id}>
                        <button className="btn ghost" type="button" onClick={() => setShown((current) => ({ ...current, [report.id]: item }))}>
                          {formatDateTime(item.created_at)} · {item.status} · {item.snapshot.title}
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : null}
                {run ? <RunView run={run} onDownload={() => void act(`csv-${run.id}`, () => downloadCsv(run.id))} /> : null}
              </article>
            );
          })}
        </Part>

        <Part label="Build a report">
          <div className="panel">
            <h3 style={{ marginTop: 0 }}>Templates</h3>
            <ul className="list">
              {templates.map((template) => (
                <li key={template.code} style={{ marginBottom: 10 }}>
                  <strong>{template.title}</strong>
                  <div className="muted" style={{ fontSize: 13 }}>{template.description}</div>
                  <button
                    className="btn ghost"
                    type="button"
                    style={{ marginTop: 6 }}
                    disabled={busy === template.code}
                    onClick={() => void act(template.code, async () => {
                      await apiFetch("/analytics/reports/", { method: "POST", ...ctx(), body: JSON.stringify({ template: template.code }) });
                      await load();
                    })}
                  >
                    Use template
                  </button>
                </li>
              ))}
            </ul>
          </div>

          <form
            className="panel"
            style={{ marginTop: 16 }}
            onSubmit={(event) => {
              event.preventDefault();
              void act("create-report", async () => {
                await apiFetch("/analytics/reports/", {
                  method: "POST",
                  ...ctx(),
                  body: JSON.stringify({ title, source_codes: picked }),
                });
                setTitle("");
                setPicked([]);
                await load();
              });
            }}
          >
            <h3 style={{ marginTop: 0 }}>Custom report</h3>
            <input aria-label="Report title" value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Report title" required />
            <div style={{ display: "grid", gap: 6, margin: "10px 0" }}>
              {sources.map((source) => (
                <label key={source.code}>
                  <input
                    type="checkbox"
                    checked={picked.includes(source.code)}
                    onChange={(event) => {
                      setPicked((current) => event.target.checked ? [...current, source.code] : current.filter((code) => code !== source.code));
                    }}
                  />{" "}
                  {source.title}
                  {source.enabled ? null : <span className="muted"> · switched off, a run will skip it</span>}
                  {source.sensitive ? (
                    <span className="muted">
                      {" "}
                      · sensitive{source.min_group_size ? `, hides groups under ${source.min_group_size}` : ""}
                    </span>
                  ) : null}
                </label>
              ))}
            </div>
            <button className="btn" type="submit" disabled={busy === "create-report" || !title.trim() || picked.length === 0}>
              Create report
            </button>
          </form>
        </Part>

        <Part label="Targets">
          <div className="panel">
            <h2 style={{ marginTop: 0 }}>Targets</h2>
            <p className="muted">
              A target is informational. Meeting it or missing it does not create a task, a payment, or any other record. If a
              figure cannot be calculated, or a group is too small to show, that is not a miss.
            </p>
            <form
              onSubmit={(event) => {
                event.preventDefault();
                void act("create-kpi", async () => {
                  await apiFetch("/analytics/kpis/", {
                    method: "POST",
                    ...ctx(),
                    body: JSON.stringify({
                      title: kpiForm.title,
                      source_code: kpiForm.source_code,
                      target: kpiForm.target,
                      direction: kpiForm.direction,
                      unit: kpiForm.unit,
                    }),
                  });
                  setKpiForm((form) => ({ ...form, title: "", target: "", unit: "" }));
                  await load();
                });
              }}
              style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}
            >
              <input aria-label="Target title" value={kpiForm.title} onChange={(event) => setKpiForm({ ...kpiForm, title: event.target.value })} placeholder="Target title" required />
              <SearchSelect aria-label="Target source" value={kpiForm.source_code} onChange={(event) => setKpiForm({ ...kpiForm, source_code: event.target.value })}>
                {sources.map((source) => <option key={source.code} value={source.code}>{source.title}</option>)}
              </SearchSelect>
              <SearchSelect aria-label="Target direction" value={kpiForm.direction} onChange={(event) => setKpiForm({ ...kpiForm, direction: event.target.value as "at_least" | "at_most" })}>
                <option value="at_least">At least</option>
                <option value="at_most">At most</option>
              </SearchSelect>
              <input aria-label="Target number" value={kpiForm.target} onChange={(event) => setKpiForm({ ...kpiForm, target: event.target.value })} placeholder="Target" inputMode="decimal" required style={{ width: 100 }} />
              <input aria-label="Target unit" value={kpiForm.unit} onChange={(event) => setKpiForm({ ...kpiForm, unit: event.target.value })} placeholder="Unit (optional)" style={{ width: 140 }} />
              <button className="btn" type="submit" disabled={busy === "create-kpi" || !kpiForm.title.trim() || !kpiForm.source_code || !kpiForm.target.trim()}>
                Save target
              </button>
            </form>
            <ul className="list" style={{ marginTop: 12 }}>
              {kpis.length === 0 ? <li className="muted">No targets yet.</li> : null}
              {kpis.map((kpi) => {
                const result = judged[kpi.id];
                return (
                  <li key={kpi.id} style={{ marginBottom: 12 }}>
                    <strong>{kpi.title}</strong>
                    <span className="muted"> · {sourceName(kpi.source_code)} · {kpi.direction === "at_least" ? "at least" : "at most"} {trimNumber(kpi.target)} {kpi.unit}</span>
                    <div>
                      <button className="btn ghost" type="button" style={{ marginTop: 6 }} disabled={busy === kpi.id} onClick={() => void act(kpi.id, async () => {
                        const next = await apiFetch<KpiResult>(`/analytics/kpis/${kpi.id}/evaluate/`, { method: "POST", ...ctx() });
                        setJudged((current) => ({ ...current, [kpi.id]: next }));
                      })}>
                        Evaluate
                      </button>{" "}
                      {homeButton("kpi", kpi.id)}
                    </div>
                    {result ? <KpiReadout result={result} /> : null}
                  </li>
                );
              })}
            </ul>
          </div>
        </Part>
      </Split>
    </section>
  );
}

function RunView({ run, onDownload }: { run: ReportRun; onDownload: () => void }) {
  const versions = Object.entries(run.snapshot.definition_versions)
    .map(([code, version]) => `${code} v${version ?? "?"}`)
    .join("; ");
  return (
    <div style={{ marginTop: 12 }}>
      <p className="muted" style={{ fontSize: 13 }}>
        {run.notice} Run of “{run.snapshot.title}” as of {formatDateTime(run.created_at)}. {versions}. Status: {run.status}.
      </p>
      {run.results.map((result) => (
        <div key={result.source} style={{ marginTop: 10 }}>
          <h4 style={{ margin: "0 0 4px" }}>{result.title}</h4>
          <SourceBody result={result} />
        </div>
      ))}
      <button className="btn ghost" type="button" style={{ marginTop: 8 }} onClick={onDownload}>
        Download CSV
      </button>
      <ExplainRun runId={run.id} />
    </div>
  );
}

/** D19 19.8, "Explain this report": the assistant explains the figures you saw. "Coming soon" until it's set up. */
function ExplainRun({ runId }: { runId: string }) {
  const router = useRouter();
  const status = useAssistantStatus();
  const [answer, setAnswer] = useState<{ parts: AnswerPart[]; suggestions: { label: string; area: string }[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setAnswer(null), [runId]);

  async function explain() {
    setBusy(true);
    setError(null);
    try {
      setAnswer(await apiFetch(`/assistant/explain/report-runs/${runId}/`, { method: "POST", ...ctx() }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "The assistant couldn't explain this report");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ marginTop: 8 }}>
      <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
        <button className="btn ghost" type="button" onClick={() => void explain()} disabled={!status?.available || busy}
          title={status && !status.available ? status.detail || status.label : undefined}>
          {busy ? "Explaining" : "Explain this report"}
        </button>
        <AssistantTag status={status} />
      </span>
      {error ? <p className="error" role="alert">{error}</p> : null}
      {answer ? <div style={{ marginTop: 8 }}><AssistantAnswer parts={answer.parts} suggestions={answer.suggestions} onOpen={(h) => router.push(h)} /></div> : null}
    </div>
  );
}

function SourceBody({ result }: { result: SourceResult }) {
  if (result.status === "failed") {
    return <p style={{ color: "var(--danger)" }}>This figure could not be calculated ({result.error}). It is not shown as zero.</p>;
  }
  if (result.status === "skipped") {
    return <p className="muted">This source is switched off, so it was skipped. It is not counted as zero.</p>;
  }
  const shown = result.rows.filter((row) => !row.suppressed);
  return (
    <div>
      {shown.length === 0 ? (
        <p className="muted">{result.suppressed_groups ? "Every group here is too small to show." : "Nothing to show yet."}</p>
      ) : (
        <Chart chart={result.chart} rows={shown} unit={result.unit} summable={result.summable} estimate={result.kind === "estimate"} title={result.title} partial={result.suppressed_groups > 0} tone={result.tone} />
      )}
      {result.suppressed_groups ? (
        <p className="muted" style={{ fontSize: 13 }}>
          {result.suppressed_groups} group{result.suppressed_groups > 1 ? "s" : ""} hidden. The total is hidden too.
        </p>
      ) : result.total !== null && !["kpi", "donut", "meter", "tiles"].includes(result.chart) ? (
        <p className="muted" style={{ fontSize: 13 }}>Total: {Number(result.total).toLocaleString("en-GB", { minimumFractionDigits: result.unit === "amount" ? 2 : 0, maximumFractionDigits: 2 })}{result.unit && result.unit !== "amount" ? ` ${result.unit}` : ""}</p>
      ) : null}
      <p className="muted" style={{ fontSize: 12 }}>
        From {result.records_considered} record{result.records_considered === 1 ? "" : "s"} you can see · v{result.definition_version ?? "?"}
      </p>
    </div>
  );
}

function KpiReadout({ result }: { result: KpiResult }) {
  const tone = result.status === "failed" ? "var(--danger)" : "var(--ink)";
  let headline = "Not compared";
  if (result.status === "failed") headline = `Could not calculate (${result.error}). This is not zero, and it is not a missed target.`;
  else if (result.status === "unavailable" && result.suppressed_groups) headline = "Not compared. A group is too small to show, so this is not a miss.";
  else if (result.status === "unavailable") headline = "Not compared. The source is switched off, so this is not a miss.";
  else if (result.status === "met") headline = `On target: ${result.value} ${result.unit}`.trim();
  else headline = `Off target: ${result.value} ${result.unit}`.trim();
  return (
    <div style={{ marginTop: 6 }}>
      <p style={{ color: tone, margin: "6px 0" }}>{headline}</p>
      <p className="muted" style={{ fontSize: 13 }}>
        {result.notice} From {result.records_considered} record{result.records_considered === 1 ? "" : "s"} you can see · v{result.definition_version ?? "?"} · {result.kind}.
      </p>
    </div>
  );
}

function trimNumber(value: string) {
  if (!value.includes(".")) return value;
  return value.replace(/0+$/, "").replace(/\.$/, "");
}

async function downloadCsv(runId: string) {
  const file = await apiFetch<{ csv: string; filename: string }>(`/analytics/runs/${runId}/export/`, ctx());
  const blob = new Blob([file.csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = file.filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
