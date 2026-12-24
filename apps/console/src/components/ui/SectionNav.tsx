"use client";

import { TabStrip } from "./TabStrip";

/** A page's sections. Inside an open record the same tabs are drawn as a line (`kind="line"`). */
export function SectionNav({ label, sections, value, onChange, kind }: {
  label: string;
  sections: { id: string; label: string; count?: number }[];
  value: string;
  onChange: (id: string) => void;
  kind?: "pill" | "line";
}) {
  if (sections.length < 2) return null;
  return <div className="section-nav"><TabStrip label={label} tabs={sections} value={value} onChange={onChange} kind={kind} /></div>;
}
