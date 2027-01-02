"use client";

/**
 * The charges of a bank or network, step by step for each kind of send: "Free up to 100, then 0.75% up to 1,000, then 7.50".
 * Used for a provider (Banks and mobile money) and for one account's own charges. The value is the typed steps, encoded (see lib/charges).
 */
import { Button } from "@/components/ui/Button";
import { EMPTY_STEP, encodeDrafts, parseDrafts, type Movement, type RateDrafts, type StepDraft } from "@/lib/charges";

const FIELDS: { key: keyof StepDraft; label: string; width: number }[] = [
  { key: "up_to", label: "Up to", width: 96 }, { key: "flat", label: "Flat", width: 80 }, { key: "percent", label: "Percent", width: 80 },
  { key: "min", label: "At least", width: 80 }, { key: "max", label: "At most", width: 80 },
];

export function RatesEditor({ value, onChange, movements }: { value: string; onChange: (v: string) => void; movements: Movement[] }) {
  const drafts: RateDrafts = parseDrafts(value);
  const set = (key: string, rows: StepDraft[]) => onChange(encodeDrafts({ ...drafts, [key]: rows }));
  return (
    <div role="group" aria-label="Charges">
      <p className="muted small" style={{ margin: "0 0 6px" }}>Leave a kind of send empty when it has no charge set. The last step covers everything above the one before it.</p>
      {movements.map((m) => {
        const rows = drafts[m.key]?.length ? drafts[m.key] : [{ ...EMPTY_STEP }];
        const change = (i: number, field: keyof StepDraft, v: string) => set(m.key, rows.map((r, n) => (n === i ? { ...r, [field]: v } : r)));
        return (
          <fieldset key={m.key} style={{ border: 0, margin: "0 0 12px", padding: 0 }}>
            <legend className="field-label" style={{ marginBottom: 4 }}>{m.label}</legend>
            {rows.map((r, i) => {
              const last = i === rows.length - 1;
              return (
                <div key={i} className="cluster" style={{ marginBottom: 6 }}>
                  {FIELDS.map((f) => (
                    <label key={f.key} className="small" style={{ display: "grid", gap: 2 }}>
                      {f.label}
                      <input inputMode="decimal" style={{ width: f.width }} aria-label={`${m.label}, step ${i + 1}: ${f.label.toLowerCase()}`}
                        disabled={f.key === "up_to" && last} placeholder={f.key === "up_to" && last ? "and above" : ""}
                        value={f.key === "up_to" && last ? "" : r[f.key]} onChange={(e) => change(i, f.key, e.target.value)} />
                    </label>
                  ))}
                  {rows.length > 1 ? <Button type="button" variant="quiet" size="small" onClick={() => set(m.key, rows.filter((_, n) => n !== i))}>Remove step</Button> : null}
                </div>
              );
            })}
            <Button type="button" variant="secondary" size="small" onClick={() => set(m.key, [...rows, { ...EMPTY_STEP }])}>Add a step</Button>
          </fieldset>
        );
      })}
    </div>
  );
}
