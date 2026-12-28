"use client";

import { useMemo } from "react";
import { Button } from "@/components/ui/Button";
import { MoneyInput } from "@/components/ui/MoneyInput";
import { useMembers } from "@/components/ui/PersonPicker";
import { fmt } from "./lib";
import { partsLeft, splitEqually, type PartsMode } from "./investmentFigures";

export type PartsValue = { mode: PartsMode; parts: Record<string, string> };

export function readParts(raw: string): PartsValue {
  try {
    const v = JSON.parse(raw) as PartsValue;
    if (v && (v.mode === "percent" || v.mode === "amount") && v.parts) return v;
  } catch { /* blank: shared equally */ }
  return { mode: "percent", parts: {} };
}

/** Who put in how much: a part each as a percentage or an amount (one switch for the list); blank for all means shared equally. */
export function InvestorParts({ value, onChange, ids, principal, currency }: {
  value: string; onChange: (v: string) => void; ids: string[]; principal: number; currency: string;
}) {
  const { members } = useMembers();
  const cur = useMemo(() => readParts(value), [value]);
  const name = (id: string) => members.find((m) => m.person_id === id)?.display_name || "Someone";
  const values = ids.map((id) => cur.parts[id] ?? "");
  const left = partsLeft(cur.mode, values, principal);
  const given = values.some((x) => x.trim() !== "");
  const show = (n: number) => (cur.mode === "percent" ? `${n}%` : fmt(n, currency));
  const set = (mode: PartsMode, list: string[]) => onChange(JSON.stringify({ mode, parts: Object.fromEntries(ids.map((id, i) => [id, list[i]])) }));
  return (
    <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
      <legend className="small"><strong>Their parts</strong> <span className="muted">(optional)</span></legend>
      <div className="cluster" role="group" aria-label="Share it out by">
        <Button type="button" size="small" variant={cur.mode === "percent" ? "secondary" : "quiet"} aria-pressed={cur.mode === "percent"} onClick={() => set("percent", ids.map(() => ""))}>Percentages</Button>
        <Button type="button" size="small" variant={cur.mode === "amount" ? "secondary" : "quiet"} aria-pressed={cur.mode === "amount"} onClick={() => set("amount", ids.map(() => ""))}>Amounts</Button>
        <Button type="button" size="small" variant="quiet" onClick={() => set(cur.mode, splitEqually(ids.length, cur.mode, principal))}>Split equally</Button>
      </div>
      {ids.map((id, i) => (
        <label key={id} className="small" style={{ display: "grid", gridTemplateColumns: "1fr 140px", gap: 8, alignItems: "center", margin: "4px 0" }}>
          <span>{name(id)} {cur.mode === "percent" ? "(%)" : `(${currency})`}</span>
          <MoneyInput value={values[i]} onChange={(x) => set(cur.mode, values.map((y, j) => (j === i ? x : y)))} aria-label={`${name(id)}'s part`} />
        </label>
      ))}
      <p className="muted small" role="status" aria-live="polite">
        {given ? (Math.abs(left) <= 0.01 ? "All shared out." : left > 0 ? `${show(left)} left to share out.` : `${show(-left)} too much.`) : "Left blank, it is shared equally."}
      </p>
    </fieldset>
  );
}
