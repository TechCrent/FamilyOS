"use client";

import { useCallback, useEffect, useState } from "react";
import { Checkbox } from "@/components/ui/Checkbox";
import { TimeInput } from "@/components/ui/TimeInput";
import { formatDate, formatDateTime } from "@/lib/format";
import { pageFor } from "@/lib/navigation";
import { assistantApi, said } from "./useAsk";

type Settings = {
  available: boolean; sections: { key: string; label: string }[];
  briefing: { enabled: boolean; time: string; covers: string[]; summary: boolean }; reminders: { enabled: boolean; scheduled: number };
};
type Made = { id: string; on: string; summary: string; sections: { key: string; title: string; empty: string; items: { text: string; type: string; id: string }[] }[] };
type Past = { id: string; on: string; summary: string; count: number };
type Reminder = { id: string; text: string; remind_at: string; status: string; repeat?: { frequency: string } | null; repeats?: string };

/** The console's daily briefing, the last 30 days' ones, and the reminders asked for here. `asked`: one opened from a notice. */
export function Briefing({ onOpen, asked }: { onOpen: (href: string) => void; asked?: string | null }) {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [made, setMade] = useState<Made | null>(null);
  const [past, setPast] = useState<Past[]>([]);
  const [reminders, setReminders] = useState<Reminder[]>([]);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    Promise.all([assistantApi<Settings>("proactive/"), assistantApi<{ briefing: Made | null }>(asked ? `briefing/?id=${encodeURIComponent(asked)}` : "briefing/"),
      assistantApi<Reminder[]>("reminders/"), assistantApi<{ briefings: Past[] }>("briefing/?all=1")])
      .then(([s, b, r, p]) => { setSettings(s); setMade(b.briefing); setReminders(r); setPast(p.briefings); })
      .catch((err) => setError(said(err, "Couldn't load the briefing")));
  }, [asked]);
  useEffect(load, [load]);

  async function show(id: string) {
    setError(null);
    try {
      setMade((await assistantApi<{ briefing: Made | null }>(`briefing/?id=${encodeURIComponent(id)}`)).briefing);
    } catch (err) {
      setError(said(err, "Couldn't open that briefing"));
    }
  }

  async function save(change: object) {
    setError(null);
    try {
      setSettings(await assistantApi<Settings>("proactive/", { method: "PUT", body: JSON.stringify(change) }));
      setReminders(await assistantApi<Reminder[]>("reminders/"));
    } catch (err) {
      setError(said(err, "That didn't work. Try again."));
    }
  }
  async function cancel(r: Reminder) {
    try {
      const next = await assistantApi<Reminder>(`reminders/${r.id}/`, { method: "DELETE" });
      setReminders((all) => all.map((x) => (x.id === r.id ? { ...next, repeats: "" } : x)));
    } catch (err) {
      setError(said(err, "Couldn't cancel it"));
    }
  }

  const problem = error ? <p className="notice notice-error" role="alert">{error}</p> : null;
  if (!settings) return problem || <p className="muted" role="status">Loading</p>;
  const b = settings.briefing;
  return (
    <div className="ai-settings">
      {problem}
      {!settings.available ? <p className="notice" role="status">FamilyAI is off for the family, so nothing is sent.</p> : null}
      <h2>Daily briefing</h2>
      <Checkbox label="Send me a daily briefing" checked={b.enabled} onChange={(e) => void save({ briefing: { enabled: e.target.checked } })} />
      {b.enabled ? (
        <>
          <label className="ui-field ai-time">Time
            <TimeInput type="time" clockLabel="Time" value={b.time} onChange={(e) => { if (e.target.value) void save({ briefing: { time: e.target.value } }); }} />
          </label>
          <fieldset className="ai-covers">
            <legend>What it covers</legend>
            {settings.sections.map((s) => (
              <Checkbox key={s.key} label={s.label} checked={b.covers.includes(s.key)}
                onChange={(e) => void save({ briefing: { covers: e.target.checked ? [...b.covers, s.key] : b.covers.filter((k) => k !== s.key) } })} />
            ))}
          </fieldset>
          <Checkbox label="Add a one-line summary" checked={b.summary} onChange={(e) => void save({ briefing: { summary: e.target.checked } })} />
        </>
      ) : null}
      {made ? (
        <section className="ai-card" aria-label="Briefing" aria-live="polite">
          <p className="ai-card-title">{formatDate(made.on, { weekday: true })}</p>
          {made.summary ? <p>{made.summary}</p> : null}
          {made.sections.map((s) => (
            <div key={s.key}>
              <h3>{s.title}</h3>
              {s.items.length ? (
                <ul className="ai-list tight">
                  {s.items.map((i, n) => {
                    const href = i.type && i.id ? pageFor({ type: i.type, id: i.id }) : null;
                    return <li key={n}>{href ? <button type="button" className="ui-btn quiet small" onClick={() => onOpen(href)}>{i.text}</button> : i.text}</li>;
                  })}
                </ul>
              ) : <p className="muted small">{s.empty}</p>}
            </div>
          ))}
        </section>
      ) : null}
      {past.length > 1 ? (
        <details className="ai-past" open={Boolean(asked)}>
          <summary>The last 30 days ({past.length})</summary>
          <ul className="ai-days">
            {past.map((p, i) => (
              <li key={p.id}>
                <button type="button" className="ai-day" aria-current={made?.id === p.id || undefined} onClick={() => void show(p.id)}>
                  <span>{i ? formatDate(p.on, { weekday: true }) : "Latest"}</span>
                  <small className="muted">{p.summary || (p.count ? `${p.count} ${p.count === 1 ? "thing" : "things"}` : "Nothing that day")}</small>
                </button>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      <h2>Reminders</h2>
      <Checkbox label="Let me ask for reminders" checked={settings.reminders.enabled} onChange={(e) => void save({ reminders: { enabled: e.target.checked } })} />
      {reminders.length ? (
        <ul className="ai-list tight">
          {reminders.map((r) => (
            <li key={r.id} className="ai-row">
              <span>{r.text}<small className="muted">{formatDateTime(r.remind_at)}{r.repeats ? ` · ${r.repeats}` : ""}{r.status === "scheduled" ? "" : r.status === "sent" ? " · Sent" : " · Cancelled"}</small></span>
              {r.status === "scheduled" || r.repeat ? (
                <button type="button" className="ui-btn quiet small" title={r.repeat ? "This and all the ones after it" : undefined} onClick={() => void cancel(r)}>
                  {r.repeat ? "Stop all" : "Cancel"}
                </button>
              ) : null}
            </li>
          ))}
        </ul>
      ) : settings.reminders.enabled ? <p className="empty-line">None yet. Try “Remind me on Friday at 9 to call the bank”.</p> : null}
    </div>
  );
}
