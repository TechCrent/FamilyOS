"use client";

import { useCallback, useEffect, useState } from "react";
import { PageHeader } from "@/components/ui/PageHeader";
import { apiFetch } from "@/lib/api";
import { askConfirm } from "@/components/ui/ask";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { formatDate } from "@/lib/format";
import { People } from "./People";
import { Usage } from "./Usage";
import { Part, Split } from "@/components/ui/Split";

type Settings = {
  enabled: boolean;
  /** Adults' questions may use the internet (stage 10). */
  web_enabled: boolean;
  monthly_cap_usd: string;
  provider: { name: string | null; ready: boolean; label: string };
  usage: { month: string; questions: number; units_in: number; units_out: number; cost_usd: string; resets_on: string };
  people_on: number;
  console_questions: number;
  status: { status: string; label: string; detail: string };
  providers: ProviderRow[];
  jobs: JobRow[];
  question_sets: { id: string; provider: string; model: string; asked: number; passed: number; seconds: string; cost_usd: string; at: string }[];
};

type ProviderRow = {
  code: string; name: string; trusted: boolean; enabled: boolean; key: string; key_setting: string;
  terms: string; terms_url: string; terms_read: string;
  price_in_per_million: string | null; price_out_per_million: string | null;
  usage: { questions: number; cost_usd: string };
};
type JobRow = {
  job: string; label: string; used_now: boolean; family_data: boolean; provider: string | null; model: string;
  fallback: string | null; fallback_model: string;
};

/**
 * The assistant (D01 Batch 11): the family switch, the monthly spending limit, this month's usage and whether an
 * AI provider is set up. Off by default; each person also turns it on for themselves in Me.
 */
export default function AssistantSettingsPage() {
  const [data, setData] = useState<Settings | null>(null);
  const [cap, setCap] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const call = useCallback(<T,>(init: RequestInit = {}) => {
    return apiFetch<T>("/assistant/settings/", { token: getToken(), familyGroupId: getFamilyGroupId(), ...init });
  }, []);

  useEffect(() => {
    call<Settings>()
      .then((d) => { setData(d); setCap(d.monthly_cap_usd); })
      .catch((err) => setError(err instanceof Error ? err.message : "Couldn't load the assistant's settings"));
  }, [call]);

  async function forget() {
    // Asks first, like other deletions in the console.
    const n = data?.console_questions || 0;
    if (!(await askConfirm(`Delete the console's ${n} past ${n === 1 ? "question" : "questions"} to the assistant? This can't be undone.`,
      { title: "Delete past questions?", confirmLabel: "Delete them", destructive: true }))) return;
    setBusy(true);
    setError(null);
    try {
      await apiFetch("/assistant/conversations/", { method: "DELETE", token: getToken(), familyGroupId: getFamilyGroupId() });
      setData((d) => (d ? { ...d, console_questions: 0 } : d));
      setMessage("The console's past questions are deleted.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't delete");
    } finally {
      setBusy(false);
    }
  }

  async function put(path: string, change: Record<string, unknown>, done: string) {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const d = await apiFetch<Settings>(path, { method: "PUT", body: JSON.stringify(change), token: getToken(), familyGroupId: getFamilyGroupId() });
      setData(d);
      setMessage(done);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't save");
    } finally {
      setBusy(false);
    }
  }

  async function save(change: Partial<{ enabled: boolean; web_enabled: boolean; monthly_cap_usd: string }>, done: string) {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const d = await call<Settings>({ method: "PUT", body: JSON.stringify(change) });
      setData(d);
      setCap(d.monthly_cap_usd);
      setMessage(done);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't save");
    } finally {
      setBusy(false);
    }
  }

  const ready = data?.providers.filter((p) => p.key === "key present") ?? [];
  const rest = data?.providers.filter((p) => p.key !== "key present") ?? [];

  return (
    <div>
      <PageHeader title="Assistant"
        intro="Answers questions from records each person can already see. Nothing is changed or sent unless the person confirms it, and it never reads the vault, welfare, health records or private relationships." />
      {message ? <p className="notice notice-done" role="status">{message}</p> : null}
      {error ? <p className="notice notice-error" role="alert">{error}</p> : null}
      {!data ? (!error ? <p className="muted" role="status">Loading</p> : null) : (
        <Split label="Assistant" kind="pill" param="tab">
          <Part label="Usage">
            <Usage paused={data.status.status === "paused_cap" ? data.status.detail : ""} resets={data.usage.resets_on} />
          </Part>

          <Part label="People"><People /></Part>

          <Part label="Providers">
            <section className="section-card">
              <h2>Provider</h2>
              <p>
                {data.provider.ready ? "Ready" : "Not set up"}{" "}
                {!data.provider.ready ? <span className="badge">Coming soon</span> : null}
              </p>
              <p className="muted">
                {data.provider.ready
                  ? "An AI provider is set up on the server."
                  : `${data.provider.label}. The API key is added on the server, never here. Until then nothing is sent anywhere.`}
              </p>
            </section>

            <section className="section-card">
              <h2>AI providers</h2>
              <p className="muted">Keys are added on the server, never here. Only providers trusted with family data can do a job that uses it.</p>
              <div style={{ display: "grid", gap: 12 }}>
                {ready.map((p) => <ProviderCard key={`${p.code}:${p.price_in_per_million}:${p.price_out_per_million}`} p={p} busy={busy}
                  onSave={(change, done) => void put(`/assistant/providers/${p.code}/`, change, done)} />)}
              </div>
              {rest.length ? (
                <details style={{ marginTop: 12 }}>
                  <summary>Not set up ({rest.length})</summary>
                  <div style={{ display: "grid", gap: 12, marginTop: 12 }}>
                    {rest.map((p) => (
                      <div key={p.code} style={{ borderTop: "1px solid var(--border, #e5e5e5)", paddingTop: 12 }}>
                        <p style={{ margin: 0 }}><strong>{p.name}</strong></p>
                        <p className="muted" style={{ margin: "4px 0" }}>To use it, add {p.key_setting} to the server&apos;s settings file.</p>
                        <Terms p={p} />
                      </div>
                    ))}
                  </div>
                </details>
              ) : null}
            </section>
          </Part>

          <Part label="Jobs">
            <section className="section-card">
              <h2>Jobs</h2>
              <p className="muted">
                Which provider and model does each job. The fallback answers when the provider fails. Phone commands are
                short requests like &quot;timer 10 minutes&quot;, sent without any family data, so any provider may do them;
                left unset, they go with Chat.
              </p>
              <div style={{ display: "grid", gap: 12 }}>
                {data.jobs.map((j) => <JobCard key={`${j.job}:${j.provider}:${j.model}:${j.fallback}:${j.fallback_model}`} j={j} providers={ready} busy={busy}
                  onSave={(change, done) => void put(`/assistant/jobs/${j.job}/`, change, done)} />)}
              </div>
            </section>
          </Part>

          {data.question_sets.length ? (
            <Part label="Comparing">
              <section className="section-card">
                <h2>Comparing providers</h2>
                <p className="muted">
                  The question set asks each one the same family questions. The check is whether it looked in the right place or
                  refused when it should; read the answers in the terminal before moving a job.
                </p>
                <div style={{ overflowX: "auto" }}>
                  <table style={{ width: "100%", textAlign: "left" }}>
                    <thead><tr><th>Provider</th><th>Model</th><th>Passed</th><th>Time each</th><th>Cost each</th><th>When</th></tr></thead>
                    <tbody>
                      {data.question_sets.map((q) => (
                        <tr key={q.id}>
                          <td>{data.providers.find((p) => p.code === q.provider)?.name ?? q.provider}</td>
                          <td>{q.model || "Default"}</td>
                          <td>{q.passed} of {q.asked}</td>
                          <td>{(Number(q.seconds) / Math.max(1, q.asked)).toFixed(1)} s</td>
                          <td>${(Number(q.cost_usd) / Math.max(1, q.asked)).toFixed(4)}</td>
                          <td>{formatDate(q.at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </Part>
          ) : null}

          <Part label="Settings">
            <section className="section-card">
              <h2>For the family</h2>
              <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input type="checkbox" checked={data.enabled} disabled={busy}
                  onChange={(e) => void save({ enabled: e.target.checked }, e.target.checked ? "Turned on for the family." : "Turned off for the family.")} />
                Let family members use the assistant
              </label>
              <p className="muted">
                {data.people_on === 1 ? "1 person has" : `${data.people_on} people have`} turned it on for themselves in Me.
                {!data.provider.ready && data.enabled ? " It starts working once the provider is set up." : ""}
              </p>
              <label style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 12 }}>
                <input type="checkbox" checked={data.web_enabled} disabled={busy}
                  onChange={(e) => void save({ web_enabled: e.target.checked }, e.target.checked ? "Internet answers turned on." : "Internet answers turned off.")} />
                Let it look things up online
              </label>
              <p className="muted">Only search words go out, never anything from the family&apos;s records. Not for children.</p>
            </section>

            <section className="section-card">
              <h2>Monthly limit</h2>
              <form onSubmit={(e) => { e.preventDefault(); void save({ monthly_cap_usd: cap }, "Monthly limit saved."); }}
                style={{ display: "flex", alignItems: "end", gap: 8 }}>
                <label style={{ display: "grid", gap: 4 }}>
                  <span>Limit in US dollars</span>
                  <input type="number" min="0" max="1000" step="1" value={cap} onChange={(e) => setCap(e.target.value)} style={{ width: 140 }} />
                </label>
                <button className="ui-btn secondary" type="submit" disabled={busy || cap === data.monthly_cap_usd}>Save</button>
              </form>
              <p className="muted">When the month&apos;s spending reaches this, the assistant pauses until the 1st of next month.</p>
            </section>

            <section className="section-card">
              <h2>The console&apos;s past questions</h2>
              <p className="muted">
                Questions from Ask FamilyAI, the command palette and report explanations. Only the console sees them; each is
                deleted 30 days after the last question.
              </p>
              <p>
                {data.console_questions} kept{" "}
                {data.console_questions ? (
                  <button className="ui-btn destructive small" type="button" disabled={busy} onClick={() => void forget()}>Delete them now</button>
                ) : null}
              </p>
            </section>
          </Part>
        </Split>
      )}
    </div>
  );
}

/** Our short reading of what the provider does with what it's sent, with its own page. */
function Terms({ p }: { p: ProviderRow }) {
  if (!p.terms) return null;
  return (
    <p className="muted" style={{ margin: "4px 0" }}>
      {p.terms}{" "}
      {p.terms_url ? <><a href={p.terms_url} target="_blank" rel="noreferrer">Its own page</a> (read {p.terms_read})</> : null}
    </p>
  );
}

function ProviderCard({ p, busy, onSave }: {
  p: ProviderRow; busy: boolean; onSave: (change: Record<string, unknown>, done: string) => void;
}) {
  const [priceIn, setPriceIn] = useState(p.price_in_per_million ?? "");
  const [priceOut, setPriceOut] = useState(p.price_out_per_million ?? "");
  const changed = priceIn !== (p.price_in_per_million ?? "") || priceOut !== (p.price_out_per_million ?? "");
  return (
    <div style={{ borderTop: "1px solid var(--border, #e5e5e5)", paddingTop: 12 }}>
      <p style={{ margin: 0 }}>
        <strong>{p.name}</strong>{" "}
        <span className="badge">{p.key === "key present" ? "Key present" : "No key"}</span>{" "}
        {p.trusted ? <span className="badge">Trusted with family data</span> : <span className="badge">Not trusted</span>}
      </p>
      <p className="muted" style={{ margin: "4px 0" }}>
        This month: {p.usage.questions} {p.usage.questions === 1 ? "request" : "requests"} · ${p.usage.cost_usd}
      </p>
      <Terms p={p} />
      <div style={{ display: "flex", flexWrap: "wrap", gap: 16, alignItems: "end" }}>
        <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <input type="checkbox" checked={p.enabled} disabled={busy}
            onChange={(e) => onSave({ enabled: e.target.checked }, e.target.checked ? `${p.name} turned on.` : `${p.name} turned off.`)} />
          On
        </label>
        <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <input type="checkbox" checked={p.trusted} disabled={busy}
            onChange={(e) => onSave({ trusted: e.target.checked }, e.target.checked ? `${p.name} is trusted with family data.` : `${p.name} is no longer trusted.`)} />
          Trusted with family data
        </label>
        <form onSubmit={(e) => { e.preventDefault(); onSave({ price_in_per_million: priceIn, price_out_per_million: priceOut }, "Prices saved."); }}
          style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "end" }}>
          <label style={{ display: "grid", gap: 4 }}>
            <span>In, $ per million</span>
            <input type="number" min="0" max="1000" step="0.01" value={priceIn} placeholder="Default"
              onChange={(e) => setPriceIn(e.target.value)} style={{ width: 120 }} />
          </label>
          <label style={{ display: "grid", gap: 4 }}>
            <span>Out, $ per million</span>
            <input type="number" min="0" max="1000" step="0.01" value={priceOut} placeholder="Default"
              onChange={(e) => setPriceOut(e.target.value)} style={{ width: 120 }} />
          </label>
          <button className="ui-btn secondary" type="submit" disabled={busy || !changed}>Save prices</button>
        </form>
      </div>
    </div>
  );
}

function JobCard({ j, providers, busy, onSave }: {
  j: JobRow; providers: ProviderRow[]; busy: boolean; onSave: (change: Record<string, unknown>, done: string) => void;
}) {
  const allowed = providers.filter((p) => p.trusted || !j.family_data);
  const [provider, setProvider] = useState(j.provider ?? "");
  const [model, setModel] = useState(j.model);
  const [fallback, setFallback] = useState(j.fallback ?? "");
  const [fallbackModel, setFallbackModel] = useState(j.fallback_model);
  const changed = provider !== (j.provider ?? "") || model !== j.model || fallback !== (j.fallback ?? "") || fallbackModel !== j.fallback_model;
  return (
    <form onSubmit={(e) => { e.preventDefault(); onSave({ provider, model, fallback: fallback || null, fallback_model: fallback ? fallbackModel : "" }, `${j.label} saved.`); }}
      style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "end", borderTop: "1px solid var(--border, #e5e5e5)", paddingTop: 12 }}>
      <p style={{ margin: 0, width: 105 }}>
        <strong>{j.label}</strong>{j.used_now ? null : <span className="muted"> · {j.family_data ? "later" : "off"}</span>}
      </p>
      <label style={{ display: "grid", gap: 4 }}>
        <span>Provider</span>
        <select value={provider} onChange={(e) => setProvider(e.target.value)} disabled={busy}>
          <option value="">{!j.family_data ? "Off (goes with Chat)" : j.provider ? "" : "As set on the server"}</option>
          {allowed.map((p) => <option key={p.code} value={p.code}>{p.name}</option>)}
        </select>
      </label>
      <label style={{ display: "grid", gap: 4 }}>
        <span>Model</span>
        <input value={model} placeholder="Provider's default" onChange={(e) => setModel(e.target.value)} style={{ width: 180 }} disabled={busy} />
      </label>
      <label style={{ display: "grid", gap: 4 }}>
        <span>Fallback</span>
        <select value={fallback} onChange={(e) => setFallback(e.target.value)} disabled={busy}>
          <option value="">None</option>
          {allowed.filter((p) => p.code !== provider).map((p) => <option key={p.code} value={p.code}>{p.name}</option>)}
        </select>
      </label>
      {fallback ? (
        <label style={{ display: "grid", gap: 4 }}>
          <span>Fallback&apos;s model</span>
          <input value={fallbackModel} placeholder="Provider's default" onChange={(e) => setFallbackModel(e.target.value)} style={{ width: 180 }} disabled={busy} />
        </label>
      ) : null}
      <button className="ui-btn secondary" type="submit" disabled={busy || !changed || (!provider && (j.family_data || !j.provider))}>Save</button>
    </form>
  );
}
