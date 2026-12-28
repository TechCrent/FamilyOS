"use client";

import { useEffect, useId, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/Button";
import { Select } from "@/components/ui/Select";
import { TextArea } from "@/components/ui/TextArea";
import { MoneyInput } from "@/components/ui/MoneyInput";
import { TextField } from "@/components/ui/TextField";
import type { ActionCard, AssistantTask, CardField } from "./types";
import { assistantApi, said } from "./useAsk";

type Values = Record<string, string | string[]>;
const INPUT = { date: "date", time: "time", moment: "datetime-local" } as const;

/** Correct what a card says before Confirm. Saving makes the card again with the same checks; it still waits for Confirm. */
export function EditCard({ card, onChange, onClose }: { card: ActionCard; onChange: (next: ActionCard) => void; onClose: () => void }) {
  const [fields, setFields] = useState<CardField[] | null>(null);
  const [values, setValues] = useState<Values>({});
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const id = useId();

  function load(chosen = "") {
    return assistantApi<{ fields: CardField[] }>(`actions/${card.id}/edit/${chosen}`).then(({ fields: next }) => {
      setFields(next);
      setError(null);
      // After another record was picked, only what goes with it is filled in again.
      setValues((now) => Object.fromEntries(next.map((f) => [f.name, chosen && !f.depends ? now[f.name] ?? f.value : f.value])));
    }, (err) => setError(said(err, "Couldn't open it. Try again.")));
  }
  useEffect(() => { void load(); }, [card.id]); // eslint-disable-line react-hooks/exhaustive-deps

  function set(f: CardField, value: string | string[]) {
    setValues((now) => ({ ...now, [f.name]: value }));
    if (f.reload && typeof value === "string" && value) void load(`?${encodeURIComponent(f.name)}=${encodeURIComponent(value)}`);
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      onChange(await assistantApi<ActionCard>(`actions/${card.id}/edit/`, { method: "POST", body: JSON.stringify({ fingerprint: card.fingerprint, values }) }));
      onClose();
    } catch (err) {
      setError(said(err, "Couldn't change it. Try again."));
      setBusy(false);
    }
  }

  const hidden = (fields || []).some((f) => f.extra);
  return (
    <form className="ai-card waiting" aria-label={`Edit: ${card.title}`} onSubmit={(e) => void save(e)}>
      <p className="ai-card-title">{card.title}</p>
      <div className="ai-card-edit">
        {!fields && !error ? <p className="muted small">Opening</p> : null}
        {(fields || []).filter((f) => more || !f.extra).map((f) => (
          <OneField key={f.name} id={`${id}-${f.name}`} f={f} value={values[f.name] ?? f.value} onChange={(v) => set(f, v)} />
        ))}
        {hidden && !more ? <button type="button" className="ui-btn quiet small" onClick={() => setMore(true)}>More details</button> : null}
      </div>
      {error ? <p className="ui-error" role="alert">{error}</p> : null}
      <div className="ai-card-do">
        {fields ? <Button type="submit" disabled={busy}>{busy ? "Saving" : "Save"}</Button>
          : error ? <Button type="button" onClick={() => void load()}>Try again</Button> : null}
        <Button type="button" variant="secondary" disabled={busy} onClick={onClose}>Back</Button>
      </div>
    </form>
  );
}

function OneField({ id, f, value, onChange }: { id: string; f: CardField; value: string | string[]; onChange: (v: string | string[]) => void }) {
  const text = Array.isArray(value) ? value.join("\n") : value;
  if (f.kind === "choice") {
    return (
      <Select id={id} label={f.label} value={text} required={f.required} onChange={(e) => onChange(e.target.value)}>
        {!f.required || !text ? <option value="">{f.required ? "Choose" : "None"}</option> : null}
        {f.options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
      </Select>
    );
  }
  if (f.kind === "many") {
    const on = Array.isArray(value) ? value : [];
    return (
      <fieldset className="ai-card-many">
        <legend>{f.label}</legend>
        {f.options.map((o) => (
          <label key={o.id}>
            <input type="checkbox" checked={on.includes(o.id)} onChange={() => onChange(on.includes(o.id) ? on.filter((x) => x !== o.id) : [...on, o.id])} />
            <span>{o.label}</span>
          </label>
        ))}
      </fieldset>
    );
  }
  if (f.kind === "long" || f.kind === "lines") {
    return <TextArea id={id} label={f.kind === "lines" ? `${f.label}, one on each line` : f.label} rows={f.kind === "lines" ? 5 : 3} required={f.required} value={text}
      onChange={(e) => onChange(f.kind === "lines" ? e.target.value.split("\n") : e.target.value)} />;
  }
  if (f.kind === "number" && f.money) {
    return <label className="ui-field" htmlFor={id}>{f.label}<MoneyInput id={id} required={f.required} value={text} onChange={onChange} /></label>;
  }
  return <TextField id={id} label={f.label} required={f.required} value={text} type={f.kind in INPUT ? INPUT[f.kind as keyof typeof INPUT] : "text"}
    inputMode={f.kind === "number" ? "decimal" : undefined} onChange={(e) => onChange(e.target.value)} />;
}

/** Correct a plan's words before Start. */
export function EditPlan({ task, onChange, onClose }: { task: AssistantTask; onChange: (next: AssistantTask) => void; onClose: () => void }) {
  const [goal, setGoal] = useState(task.goal);
  const [steps, setSteps] = useState(task.steps.map((s) => s.text));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const id = useId();

  async function save(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      onChange(await assistantApi<AssistantTask>(`tasks/${task.id}/edit/`, { method: "POST", body: JSON.stringify({ goal, steps }) }));
      onClose();
    } catch (err) {
      setError(said(err, "Couldn't change it. Try again."));
      setBusy(false);
    }
  }

  return (
    <form className="ai-card waiting" aria-label="Edit the plan" onSubmit={(e) => void save(e)}>
      <div className="ai-card-edit">
        <TextField id={`${id}-goal`} label="Plan" required maxLength={300} value={goal} onChange={(e) => setGoal(e.target.value)} />
        {steps.map((s, i) => (
          <TextArea key={i} id={`${id}-${i}`} label={`Step ${i + 1}`} rows={2} required maxLength={200} value={s}
            onChange={(e) => setSteps((now) => now.map((x, n) => (n === i ? e.target.value : x)))} />
        ))}
      </div>
      {error ? <p className="ui-error" role="alert">{error}</p> : null}
      <div className="ai-card-do">
        <Button type="submit" disabled={busy}>{busy ? "Saving" : "Save"}</Button>
        <Button type="button" variant="secondary" disabled={busy} onClick={onClose}>Back</Button>
      </div>
    </form>
  );
}
