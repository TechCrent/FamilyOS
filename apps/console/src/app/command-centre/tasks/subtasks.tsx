"use client";

import { Button } from "@/components/ui/Button";
import { PersonPicker } from "@/components/ui/PersonPicker";

/** A subtask written in a form: the New task form holds several, as text, until the task is created. */
export type SubtaskDraft = { title: string; assignee: string; due_date: string };

const BLANK: SubtaskDraft = { title: "", assignee: "", due_date: "" };
const read = (value: string): SubtaskDraft[] => (value ? (JSON.parse(value) as SubtaskDraft[]) : []);

/** What the server is sent: rows left without a title, a person or a date are dropped. */
export function subtaskBodies(value: string) {
  return read(value)
    .filter((r) => r.title.trim() || r.assignee || r.due_date)
    .map((r) => ({ title: r.title.trim(), assignee: r.assignee || undefined, due_date: r.due_date || undefined }));
}

export function SubtasksField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const rows = read(value);
  const save = (next: SubtaskDraft[]) => onChange(JSON.stringify(next));
  const set = (i: number, change: Partial<SubtaskDraft>) => save(rows.map((r, n) => (n === i ? { ...r, ...change } : r)));
  return (
    <div role="group" aria-label="Subtasks">
      <p className="field-label" style={{ margin: "0 0 6px" }}>Subtasks (optional)</p>
      {rows.map((r, i) => (
        <div key={i} className="subtask-draft">
          <label className="ui-field">
            <span className="field-label">{`Subtask ${i + 1}`}</span>
            <input value={r.title} maxLength={255} placeholder="What needs doing?" onChange={(e) => set(i, { title: e.target.value })} />
          </label>
          <PersonPicker label="Who does it (optional)" value={r.assignee} onChange={(assignee) => set(i, { assignee })} />
          <label className="ui-field">
            <span className="field-label">Due (optional)</span>
            <input type="date" value={r.due_date} onChange={(e) => set(i, { due_date: e.target.value })} />
          </label>
          <Button type="button" variant="quiet" size="small" aria-label={`Remove subtask ${i + 1}`} onClick={() => save(rows.filter((_, n) => n !== i))}>Remove</Button>
        </div>
      ))}
      <Button type="button" variant="secondary" size="small" onClick={() => save([...rows, BLANK])}>Add a subtask</Button>
    </div>
  );
}
