"use client";

/** Pieces of the Operations overview: service card, uptime bar, ring, plans table, issue row. */
import { useState, type ReactNode } from "react";
import {
  Bot, Database, HardDrive, Layers, Mail, MonitorSmartphone, Server, Smartphone, TriangleAlert, CircleX, CircleCheck, Cpu, RefreshCw, Check,
} from "lucide-react";
import { CountUp } from "@/components/ui/CountUp";
import {
  ago, cardLine, countedHow, detailRows, money, statusTone, uptimeRuns, WORDS, type Issue, type OpsCard, type Overview, type UptimeHour,
} from "@/lib/opsOverview";

const ICONS: Record<string, ReactNode> = {
  server: <Server size={18} />, database: <Database size={18} />, redis: <Layers size={18} />, worker: <Cpu size={18} />,
  storage: <HardDrive size={18} />, email: <Mail size={18} />, push: <Smartphone size={18} />, familyai: <Bot size={18} />,
  console: <MonitorSmartphone size={18} />,
};

function hourLabel(at: string) {
  return new Date(at).toLocaleString(undefined, { weekday: "short", hour: "2-digit", minute: "2-digit" });
}

export function Dot({ status, live = false }: { status: string | null; live?: boolean }) {
  return <span className={`ops-dot ops-${statusTone(status)}${live ? " ops-live" : ""}`} aria-hidden="true" />;
}

/** One segment per hour; hovering one names the hour and what happened. */
export function UptimeBar({ hours, tall = false }: { hours: UptimeHour[]; tall?: boolean }) {
  const [shown, setShown] = useState<UptimeHour | null>(null);
  const runs = uptimeRuns(hours);
  const worst = runs.filter((r) => r.status === "down").length;
  return (
    <div className={`ops-uptime${tall ? " ops-uptime-tall" : ""}`}>
      <div className="ops-uptime-bar" role="img" aria-label={`Last 7 days, one segment per hour; ${worst ? `${worst} outages` : "no outages"}`}
        onMouseLeave={() => setShown(null)}>
        {hours.map((h) => (
          <span key={h.at} className={`ops-seg ops-${statusTone(h.status)}`} onMouseEnter={() => setShown(h)} />
        ))}
      </div>
      <div className="ops-uptime-readout" aria-live="off">
        {shown ? `${hourLabel(shown.at)} · ${shown.status ? WORDS[shown.status] : "No record"}` : "7 days ago"}
        {shown ? null : <span>now</span>}
      </div>
    </div>
  );
}

/** A ring drawn from empty to its value. */
export function Ring({ value, label }: { value: number; label: string }) {
  const r = 16;
  const length = 2 * Math.PI * r;
  const share = Math.max(0, Math.min(100, value));
  const tone = share < 10 ? "danger" : share < 20 ? "warning" : "ok";
  return (
    <svg className={`ops-ring ops-${tone}`} width="44" height="44" viewBox="0 0 44 44" role="img" aria-label={label}>
      <circle cx="22" cy="22" r={r} className="ops-ring-track" />
      <circle cx="22" cy="22" r={r} className="ops-ring-value" strokeDasharray={length}
        style={{ strokeDashoffset: length * (1 - share / 100) }} />
      <text x="22" y="26" textAnchor="middle">{Math.round(share)}%</text>
    </svg>
  );
}

export type CheckState = "idle" | "busy" | "done";

/** Checks one service now: spins while it runs, then shows a tick. */
export function CheckButton({ name, state, disabled, onCheck, wide = false }: {
  name: string; state: CheckState; disabled: boolean; onCheck: () => void; wide?: boolean;
}) {
  const words = state === "busy" ? "Checking…" : state === "done" ? "Checked" : "Check now";
  return (
    <button type="button" className={wide ? "btn ops-run" : `ops-check ops-check-${state}`} onClick={onCheck} disabled={disabled}
      aria-label={`${words}: ${name}`} title={wide ? undefined : words}>
      {state === "done" ? <Check size={16} aria-hidden="true" /> : <RefreshCw size={16} className={state === "busy" ? "ops-spin" : undefined} aria-hidden="true" />}
      {wide ? words : null}
    </button>
  );
}

export function ServiceCard({ card, index, flash, now, check, onOpen }: {
  card: OpsCard; index: number; flash: boolean; now: Date; check: ReactNode; onOpen: () => void;
}) {
  const free = card.key === "storage" && typeof card.detail.free_percent === "number" ? card.detail.free_percent : null;
  return (
    <div className="ops-card-wrap">
    <button type="button" className={`ops-card ops-card-${statusTone(card.status)}${flash ? " ops-flash" : ""}`}
      style={{ animationDelay: `${index * 40}ms` }} onClick={onOpen} aria-label={`${card.name}: ${WORDS[card.status]}. Details`}>
      <div className="ops-card-head">
        <span className="ops-card-icon">{ICONS[card.key]}</span>
        <strong>{card.name}</strong>
        <Dot status={card.status} />
      </div>
      <div className="ops-card-line">
        <span>{cardLine(card)}</span>
        {free !== null ? <Ring value={free} label={`${free}% free`} /> : null}
      </div>
      <div className="ops-card-meta">
        <span>{WORDS[card.status]}</span>
        <span>checked {ago(card.checked_at, now)}</span>
        {card.latency_ms !== null && card.status !== "skipped" ? <span><CountUp value={Math.round(card.latency_ms)} /> ms</span> : null}
        {card.uptime.percent !== null ? <span>{card.uptime.percent}% up</span> : null}
      </div>
      <UptimeBar hours={card.uptime.hours} />
    </button>
    {check}
    </div>
  );
}

export function CardDetail({ card, now, check }: { card: OpsCard; now: Date; check: ReactNode }) {
  const rows = detailRows(card.detail);
  return (
    <div className="ops-detail">
      <p className="ops-detail-state"><Dot status={card.status} /> {WORDS[card.status]} · {cardLine(card)}</p>
      <p className="muted small">Checked {ago(card.checked_at, now)}{card.latency_ms !== null ? ` · ${card.latency_ms} ms` : ""}
        {card.uptime.percent !== null ? ` · ${card.uptime.percent}% up this week` : ""}</p>
      {check}
      <h3>Last 7 days</h3>
      <UptimeBar hours={card.uptime.hours} tall />
      {rows.length ? (
        <>
          <h3>Details</h3>
          <dl className="ops-detail-list">
            {rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
          </dl>
        </>
      ) : null}
    </div>
  );
}

export function PlansTable({ plans }: { plans: Overview["plans"] }) {
  const show = (usd: number | null, local: number | null, atLeast = false) => {
    const words = money(usd, local, plans.local_currency);
    return atLeast && usd !== null ? `from ${words}` : words;
  };
  return (
    <>
      <div className="ops-table-wrap">
        <table className="ops-table">
          <thead><tr><th>Cost</th><th>How it&apos;s counted</th><th>This month</th><th>Month-end estimate</th></tr></thead>
          <tbody>
            {plans.rows.map((r) => (
              <tr key={r.key}>
                <th scope="row">{r.name}{r.plan ? <span className="muted small"> · {r.plan}</span> : null}</th>
                <td>{countedHow(r)}</td>
                <td>{show(r.spent_usd, r.spent_local, r.at_least)}</td>
                <td>{show(r.month_end_estimate_usd, r.month_end_estimate_local, r.at_least)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot><tr>
            <th scope="row">Total</th><td />
            <td>{show(plans.totals.spent_usd, plans.totals.spent_local, plans.totals.at_least)}</td>
            <td>{show(plans.totals.month_end_estimate_usd, plans.totals.month_end_estimate_local, plans.totals.at_least)}</td>
          </tr></tfoot>
        </table>
      </div>
      {plans.local_rate && plans.local_currency !== "USD"
        ? <p className="muted small">Uses {plans.local_rate} {plans.local_currency} to $1.</p> : null}
      {plans.rows.some((r) => r.kind === "fixed") ? null : (
        <p className="muted small">To include your hosting and other bills, set MONTHLY_COSTS on the server.</p>
      )}
    </>
  );
}

const ISSUE_ICONS = { down: <CircleX size={18} />, attention: <TriangleAlert size={18} />, resolved: <CircleCheck size={18} /> };

export function IssueRow({ issue }: { issue: Issue }) {
  return (
    <li className={`ops-issue ops-issue-${issue.severity}`}>
      <span className="ops-issue-icon">{ISSUE_ICONS[issue.severity]}</span>
      <div>
        <strong>{issue.title}</strong>
        {issue.body ? <p>{issue.body}</p> : null}
      </div>
      <time dateTime={issue.at}>{ago(issue.at)}</time>
    </li>
  );
}
