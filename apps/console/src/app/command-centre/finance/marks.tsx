"use client";

/**
 * "Which place is it for?" on money forms, and a record's places. Offered only when the server names places
 * (GET entities/<id>/places-to-mark/). One place means all of it; "Split it" asks how much for each.
 */
import { useEffect, useState } from "react";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import type { FieldSpec } from "@/components/ui/FormDialog";
import { MoneyInput } from "@/components/ui/MoneyInput";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { choiceFromMarks, encodeChoice, markProblem, marksFromChoice, marksLine, NO_PLACE, parseChoice, placeKey, SPLIT, type Mark, type MarkPlace, type MarkRow } from "@/lib/moneyMarks";
import { send } from "./lib";

/** The places a record in this book may be for. Empty (so nothing shows) until the server answers, or when it names none. */
export function usePlacesToMark(base: string): MarkPlace[] {
  const [got, setGot] = useState<{ base: string; places: MarkPlace[] } | null>(null);
  useEffect(() => {
    let live = true;
    send<{ places?: MarkPlace[] }>(`${base}/places-to-mark/`, "GET")
      .then((r) => { if (live) setGot({ base, places: r.places || [] }); })
      .catch(() => { if (live) setGot({ base, places: [] }); });
    return () => { live = false; };
  }, [base]);
  return got?.base === base ? got.places : [];
}

/** The select, and the amounts when it is split. The value is the encoded choice (see moneyMarks). */
export function MarkPicker({ places, value, onChange, label = "Which place is it for?" }: { places: MarkPlace[]; value: string; onChange: (v: string) => void; label?: string }) {
  const c = parseChoice(value);
  if (!places.length) return null;
  const set = (next: Partial<typeof c>) => onChange(encodeChoice({ ...c, ...next }));
  return (
    <div className="mark-picker" role="group" aria-label={label}>
      <SearchSelect aria-label={label} value={c.choice} onChange={(e) => set({ choice: e.target.value })}>
        <option value={NO_PLACE}>{label} (none)</option>
        {places.map((p) => <option key={placeKey(p)} value={placeKey(p)}>{p.name}</option>)}
        {places.length > 1 || c.choice === SPLIT ? <option value={SPLIT}>Split it</option> : null}
      </SearchSelect>
      {c.choice === SPLIT ? places.map((p) => (
        <label key={placeKey(p)} className="small" style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 4 }}>
          <span style={{ flex: 1 }}>{p.name}</span>
          <MoneyInput aria-label={`Amount for ${p.name}`} value={c.amounts[placeKey(p)] || ""} onChange={(v) => set({ amounts: { ...c.amounts, [placeKey(p)]: v } })} style={{ width: 130 }} />
        </label>
      )) : null}
    </div>
  );
}

/** A form field for askForm, or nothing when no place is offered. */
export function markField(places: MarkPlace[], defaultValue = ""): FieldSpec[] {
  return places.length ? [{
    name: "marks", label: "Which place is it for?", type: "custom", defaultValue, help: "Optional.",
    render: (value, onChange) => <MarkPicker places={places} value={value} onChange={onChange} />,
  }] : [];
}

/** What a form sends: `marks` (or nothing), after checking a split against the amount. Throws a plain sentence for the form to show. */
export function marksToSend(value: unknown, places: MarkPlace[], total: string): { marks?: MarkRow[] } {
  const c = parseChoice(typeof value === "string" ? value : "");
  const problem = markProblem(c, places, total);
  if (problem) throw new Error(problem);
  const marks = marksFromChoice(c, places);
  return marks ? { marks } : {};
}

/** A transaction's places, with a button to change them only when the server says it can (can_change). */
export function TxPlaces({ base, tx, places, onChanged }: { base: string; tx: { id: string; reference: string; amount: string; marks?: Mark[] }; places: MarkPlace[]; onChanged: () => void }) {
  const [state, setState] = useState<{ marks: Mark[]; can_change: boolean } | null>(null);
  useEffect(() => {
    if (!places.length) return;
    let live = true;
    send<{ marks: Mark[]; can_change: boolean }>(`${base}/transactions/${tx.id}/marks/`, "GET").then((r) => { if (live) setState(r); }).catch(() => { if (live) setState(null); });
    return () => { live = false; };
  }, [base, tx.id, places.length]);
  const marks = state?.marks ?? tx.marks ?? [];
  const line = marksLine(marks);
  function change() {
    void askForm({
      title: `Places for ${tx.reference}`, submitLabel: "Save", intro: "Choose none to take it off every place.",
      fields: markField(places, encodeChoice(choiceFromMarks(marks, places, tx.amount))),
      onSubmit: async (v) => {
        const sent = marksToSend(v.marks, places, tx.amount);
        await send(`${base}/transactions/${tx.id}/marks/`, "POST", { marks: sent.marks ?? [] });
        onChanged();
      },
    });
  }
  const may = Boolean(state?.can_change) && marks.every((m) => m.target_id); // one of them is hidden from us: leave it alone
  if (!line && !may) return null;
  return (
    <div className="muted small">{line}{may ? <>{line ? " " : ""}<Button type="button" size="small" variant="quiet" onClick={change}>{line ? "Change places" : "Choose a place"}</Button></> : null}</div>
  );
}
