"use client";

import { useEffect, useState } from "react";
import { Chart } from "@/components/charts/Chart";
import { Select } from "@/components/ui/Select";
import { apiFetch } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { getFamilyGroupId, getToken } from "@/lib/session";

type Member = { account: string; name: string; questions: number; calls: number; units_in: number; units_out: number; cost_usd: string };
type UsageData = {
  month: string; questions: number; units_in: number; units_out: number; cost_usd: string; monthly_cap_usd: string;
  members: Member[]; unsplit: { units: number; cost_usd: string };
  months: { month: string; questions: number; cost_usd: string }[];
};

const count = (n: number) => n.toLocaleString("en-GB");
const usd = (v: string | number, digits = 2) => `$${Number(v).toFixed(digits)}`;
const monthName = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("en-GB", { month: "long", year: "numeric" });
const shortMonth = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("en-GB", { month: "short", year: "2-digit" });

/** Usage per person for a month: counts, tokens and cost only, never what anyone asked. */
export function Usage({ paused, resets }: { paused: string; resets: string }) {
  const [month, setMonth] = useState("");
  const [data, setData] = useState<UsageData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    apiFetch<UsageData>(`/assistant/usage/${month ? `?month=${month.slice(0, 7)}` : ""}`, { token: getToken(), familyGroupId: getFamilyGroupId() })
      .then((d) => { if (live) { setData(d); setError(null); } })
      .catch((err) => { if (live) setError(err instanceof Error ? err.message : "Couldn't load the usage"); });
    return () => { live = false; };
  }, [month]);

  if (error) return <section className="section-card"><h2>Usage</h2><p className="notice notice-error" role="alert">{error}</p></section>;
  if (!data) return <section className="section-card"><h2>Usage</h2><p className="muted" role="status">Loading</p></section>;

  const current = data.month === data.months[0]?.month || !data.months.length;
  const counted = data.members.reduce((n, m) => n + Number(m.cost_usd), 0);
  const left = Number(data.unsplit.cost_usd) >= 0.0001 || data.unsplit.units > 0;
  const tiles: [string, string, string?][] = [
    ["Questions", count(data.questions)],
    ["Spent", usd(data.cost_usd), current ? `of ${usd(data.monthly_cap_usd)}` : undefined],
    ["Tokens", count(data.units_in + data.units_out), `${count(data.units_in)} in, ${count(data.units_out)} out`],
    ["Average question", data.questions ? usd(counted / data.questions, 3) : "None yet"],
  ];
  return (
    <section className="section-card">
      <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "end", justifyContent: "space-between" }}>
        <h2 style={{ margin: 0 }}>Usage</h2>
        {data.months.length > 1 ? (
          <Select label="Month" value={data.month} onChange={(e) => setMonth(e.target.value)}>
            {data.months.map((m) => <option key={m.month} value={m.month}>{monthName(m.month)}</option>)}
          </Select>
        ) : <span className="muted">{monthName(data.month)}</span>}
      </div>
      <dl style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 16, margin: "16px 0" }}>
        {tiles.map(([label, value, note]) => (
          <div key={label}>
            <dt className="muted" style={{ fontSize: "var(--fs-meta)" }}>{label}</dt>
            <dd style={{ margin: 0, fontSize: 24, fontWeight: 600 }}>{value}</dd>
            {note ? <dd className="muted" style={{ margin: 0, fontSize: "var(--fs-meta)" }}>{note}</dd> : null}
          </div>
        ))}
      </dl>
      {data.members.length > 1 ? (
        <>
          <h3 style={{ fontSize: "var(--fs-body)" }}>Spent per person, in US dollars</h3>
          <Chart chart="ranked" unit="amount" title="Spent per person, in US dollars"
            rows={data.members.map((m) => ({ label: m.name, value: Number(m.cost_usd) }))} />
        </>
      ) : null}
      {data.members.length || left ? (
        <div className="ui-table-wrap">
          <table className="ui-table">
            <thead>
              <tr>
                <th scope="col">Person</th><th scope="col" className="num">Questions</th><th scope="col" className="num">Tokens in</th>
                <th scope="col" className="num">Tokens out</th><th scope="col" className="num">Spent</th><th scope="col" className="num">Share</th>
              </tr>
            </thead>
            <tbody>
              {data.members.map((m) => (
                <tr key={m.account}>
                  <td>{m.name}</td><td className="num">{count(m.questions)}</td><td className="num">{count(m.units_in)}</td>
                  <td className="num">{count(m.units_out)}</td><td className="num">{usd(m.cost_usd, 3)}</td>
                  <td className="num">{share(m.cost_usd, data.cost_usd)}</td>
                </tr>
              ))}
              {left ? (
                <tr>
                  <td className="muted">Not counted per person</td><td className="num" /><td className="num" colSpan={2}>{count(data.unsplit.units)}</td>
                  <td className="num">{usd(data.unsplit.cost_usd, 3)}</td><td className="num">{share(data.unsplit.cost_usd, data.cost_usd)}</td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      ) : <p className="muted">Nobody has used it this month.</p>}
      {data.months.length > 1 ? (
        <>
          <h3 style={{ fontSize: "var(--fs-body)" }}>Spent each month, in US dollars</h3>
          <Chart chart="columns" unit="amount" title="Spent each month, in US dollars"
            rows={[...data.months].reverse().map((m) => ({ label: shortMonth(m.month), value: Number(m.cost_usd) }))} />
        </>
      ) : null}
      <p className="muted">
        {paused ? `${paused} ` : ""}
        Numbers only: what anyone asked, was told or has remembered is never shown here.
        {left ? " Some use isn't linked to a person." : ""}
        {current ? ` The monthly limit starts again on ${formatDate(resets)}.` : ""}
      </p>
    </section>
  );
}

function share(part: string, whole: string) {
  const all = Number(whole);
  if (!(all > 0)) return "";
  const pct = (Number(part) / all) * 100;
  return pct > 0 && pct < 1 ? "Under 1%" : pct > 99 && pct < 100 ? "Over 99%" : `${Math.round(pct)}%`;
}
