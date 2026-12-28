"use client";
import { useState } from "react";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { DATE_MIN } from "@/lib/dates";

/** `period` is a preset name from the server, or "custom" with `from` and `to` set. */
export type Period = { period: string; from: string; to: string };

export const PERIOD_PRESETS = [["this_month", "This month"], ["last_month", "Last month"], ["last_3_months", "The last 3 months"],
  ["this_year", "This year"], ["last_year", "Last year"], ["all", "All time"]] as const;

export const THIS_MONTH: Period = { period: "this_month", from: "", to: "" };
export const ALL_TIME: Period = { period: "all", from: "", to: "" };

const CUSTOM = "custom";

/** The query text for the server: "period=x" or "from=..&to=..", no leading ? or &. */
export function periodQuery(p: Period): string {
  if (p.period === CUSTOM && p.from && p.to) return `from=${encodeURIComponent(p.from)}&to=${encodeURIComponent(p.to)}`;
  return `period=${PERIOD_PRESETS.some(([v]) => v === p.period) ? p.period : "this_month"}`;
}

function problem(from: string, to: string): string {
  if (!from || !to) return "Choose both dates.";
  if (to < from) return "The end date is before the start date.";
  return "";
}

export function PeriodPicker({ value, onChange, label = "Period" }: { value: Period; onChange: (p: Period) => void; label?: string }) {
  const custom = value.period === CUSTOM;
  const [open, setOpen] = useState(custom);
  const [from, setFrom] = useState(value.from);
  const [to, setTo] = useState(value.to);
  const showDates = open || custom;
  const error = showDates ? problem(from, to) : "";

  const pick = (v: string) => {
    if (v === CUSTOM) {
      setOpen(true);
      if (!problem(from, to)) onChange({ period: CUSTOM, from, to });
      return;
    }
    setOpen(false);
    onChange({ period: v, from: "", to: "" });
  };
  const dates = (nextFrom: string, nextTo: string) => {
    setFrom(nextFrom);
    setTo(nextTo);
    if (!problem(nextFrom, nextTo)) onChange({ period: CUSTOM, from: nextFrom, to: nextTo });
  };

  return (
    <div className="period-picker" style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", minWidth: 0 }}>
      <SearchSelect className="ui-input" aria-label={label} value={showDates ? CUSTOM : value.period} onChange={(e) => pick(e.target.value)}
        style={{ maxWidth: 220 }}>
        {PERIOD_PRESETS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        <option value={CUSTOM}>Between two dates</option>
      </SearchSelect>
      {showDates ? (
        <>
          <label className="small">From <input className="ui-input" type="date" min={DATE_MIN} value={from} onChange={(e) => dates(e.target.value, to)} /></label>
          <label className="small">To <input className="ui-input" type="date" min={DATE_MIN} value={to} onChange={(e) => dates(from, e.target.value)} /></label>
          {error ? <p className="muted small" role="alert" style={{ flexBasis: "100%", margin: 0 }}>{error}</p> : null}
        </>
      ) : null}
    </div>
  );
}
