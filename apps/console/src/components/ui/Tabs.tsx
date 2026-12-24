"use client";

import { TabStrip } from "./TabStrip";

export function Tabs({ tabs, value, onChange, label, kind }: {
  tabs: { id: string; label: string; count?: number }[];
  value: string;
  onChange: (id: string) => void;
  label: string;
  kind?: "pill" | "line";
}) {
  return <div className="section-nav"><TabStrip idBase="" label={label} tabs={tabs} value={value} onChange={onChange} kind={kind} /></div>;
}
