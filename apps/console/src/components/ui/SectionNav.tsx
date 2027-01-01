"use client";

import { TabStrip } from "./TabStrip";
import { useCrumb } from "./Crumbs";

/** A page's sections. Inside an open record the same tabs are drawn as a line (`kind="line"`). */
export function SectionNav({ label, sections, value, onChange, kind, crumb }: {
  label: string;
  sections: { id: string; label: string; count?: number }[];
  value: string;
  onChange: (id: string) => void;
  kind?: "pill" | "line";
  /** The trail level this page-level section takes (it shows once you are not on the first section). Leave out for none. */
  crumb?: number;
}) {
  const first = sections[0];
  const here = sections.find((x) => x.id === value);
  useCrumb(crumb ?? 1, here?.label, () => { if (first) onChange(first.id); }, crumb !== undefined && sections.length > 1 && first?.id !== value);
  if (sections.length < 2) return null;
  return <div className="section-nav"><TabStrip label={label} tabs={sections} value={value} onChange={onChange} kind={kind} /></div>;
}
