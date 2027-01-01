"use client";

import { useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Button } from "./Button";
import { Dialog } from "./Dialog";
import { PersonPicker, type FamilyMember } from "./PersonPicker";
import { errorMessage } from "@/lib/useApi";
import { DATE_MIN, dateMax, dateProblem } from "@/lib/dates";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { TimeInput } from "@/components/ui/TimeInput";
import { MoneyInput } from "@/components/ui/MoneyInput";

type Base = {
  name: string; label: string; help?: string; required?: boolean; hidden?: boolean;
  /** Show the field only while the other answers call for it. */
  when?: (values: FormValues) => boolean;
};

export type FieldSpec =
  | (Base & {
      type: "text" | "textarea" | "email" | "tel" | "url" | "password" | "color";
      defaultValue?: string;
      placeholder?: string;
      maxLength?: number;
      /** Offered as suggestions; any other text is still accepted. */
      suggestions?: { value: string; label: string }[];
    })
  | (Base & { type: "number" | "money"; defaultValue?: string | number; min?: number; max?: number; step?: number; currency?: string })
  | (Base & { type: "date" | "time" | "datetime"; defaultValue?: string; min?: string; max?: string })
  | (Base & { type: "select"; options: { value: string; label: string }[]; defaultValue?: string; placeholder?: string })
  | (Base & { type: "checkbox"; defaultValue?: boolean })
  | (Base & { type: "person"; defaultValue?: string; valueKey?: "username" | "person_id"; includeDeceased?: boolean; taken?: string[] })
  /** A control of the page's own, given its value, a way to change it, and the other answers. */
  | (Base & { type: "custom"; defaultValue?: string; /** Runs before the form is sent, which then reads the answers as they are after it. */ hold?: () => Promise<void>; render: (value: string, onChange: (value: string) => void, values: FormValues) => ReactNode })
  | (Base & { type: "people"; defaultValue?: string[]; valueKey?: "username" | "person_id"; includeDeceased?: boolean; extra?: FamilyMember[]; taken?: string[] });

export type FormValues = Record<string, string | boolean | string[]>;

let submitting = false;

/**
 * True while a form dialog is starting its submit. A page that wraps actions in its own
 * error handling checks this when an action starts: if a dialog started it, the error must go
 * back to the dialog (which stays open with the message and the typed values) instead of to the
 * page, which would close the dialog and lose the input (F.2, F.16).
 */
export function isDialogSubmitting() {
  return submitting;
}

/** Start a submit with the flag up. Runners read it synchronously, before their first await. */
function startSubmit<T>(start: () => T): T {
  submitting = true;
  try {
    return start();
  } finally {
    submitting = false;
  }
}

export type FormSpec = {
  title: string;
  intro?: ReactNode;
  fields: FieldSpec[];
  submitLabel?: string;
  /** Shown while onSubmit runs, e.g. "Saving". */
  pendingLabel?: string;
  /** Use the danger button for a hard-to-undo act. */
  destructive?: boolean;
  /**
   * Runs inside the dialog. Throw to keep it open: the server message is shown, and field
   * errors from `error.details` are placed under their fields. Values typed are kept.
   */
  onSubmit?: (values: FormValues) => Promise<unknown> | unknown;
};

function initialValues(fields: FieldSpec[]): FormValues {
  const values: FormValues = {};
  for (const field of fields) {
    if (field.type === "checkbox") values[field.name] = field.defaultValue ?? false;
    else if (field.type === "people") values[field.name] = field.defaultValue ?? [];
    else values[field.name] = field.defaultValue === undefined ? "" : String(field.defaultValue);
  }
  return values;
}

function fieldErrors(error: unknown, fields: FieldSpec[]): Record<string, string> {
  const details = (error as { details?: unknown } | null)?.details;
  if (!details || typeof details !== "object" || Array.isArray(details)) return {};
  const names = new Set(fields.map((f) => f.name));
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(details as Record<string, unknown>)) {
    if (!names.has(key)) continue;
    out[key] = Array.isArray(value) ? value.map(String).join(" ") : String(value);
  }
  return out;
}

function isEmpty(value: FormValues[string]) {
  return value === "" || (Array.isArray(value) && value.length === 0);
}

/**
 * A form in a dialog. Every control has a visible label; required fields say so in the label.
 * The dialog does not close while submitting and keeps what the person typed on failure.
 */
type FormDialogProps = {
  open: boolean;
  spec: FormSpec;
  onClose: () => void;
  onDone?: (values: FormValues, result: unknown) => void;
};

export function FormDialog(props: FormDialogProps) {
  // Mounting the body only while open gives each opening fresh values and no stale errors.
  return props.open ? <FormDialogBody {...props} /> : null;
}

function FormDialogBody({ spec, onClose, onDone }: FormDialogProps) {
  const formId = useId();
  const [values, setValues] = useState<FormValues>(() => initialValues(spec.fields));
  const [pending, setPending] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const latestValues = useRef(values);
  latestValues.current = values;

  const visible = spec.fields.filter((f) => !f.hidden && (!f.when || f.when(values)));
  const missing = visible.filter((f) => f.required && f.type !== "checkbox" && isEmpty(values[f.name]));

  function set(name: string, value: FormValues[string]) {
    setValues((current) => ({ ...current, [name]: value }));
    setErrors((current) => {
      if (!current[name]) return current;
      const next = { ...current };
      delete next[name];
      return next;
    });
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending) return;
    if (missing.length) {
      setFormError(`Fill in: ${missing.map((f) => f.label).join(", ")}.`);
      return;
    }
    // Dates run from 1900 (or the field's own min) to ten years ahead (phase 5), even when typed rather than picked.
    const badDates: Record<string, string> = {};
    for (const f of visible) {
      if (f.type !== "date") continue;
      const problem = dateProblem(String(values[f.name] ?? ""), f.min, f.max);
      if (problem) badDates[f.name] = problem;
    }
    if (Object.keys(badDates).length) {
      setErrors(badDates);
      setFormError("Check the dates.");
      return;
    }
    setPending(true);
    setFormError(null);
    try {
      // A field may need a moment (a charge being worked out): the form is then read as it is after.
      const holds = visible.flatMap((f) => (f.type === "custom" && f.hold ? [f.hold()] : []));
      const final = holds.length ? (await Promise.all(holds), latestValues.current) : values;
      const result = await startSubmit(() => (spec.onSubmit ? spec.onSubmit(final) : undefined));
      setPending(false);
      onDone?.(values, result);
    } catch (failure) {
      setPending(false);
      setErrors(fieldErrors(failure, spec.fields));
      // After a partly done "add several", only the people who failed stay chosen, so a retry never adds anyone twice.
      const keep = (failure as { keepValues?: FormValues } | null)?.keepValues;
      if (keep) setValues((current) => ({ ...current, ...keep }));
      setFormError(errorMessage(failure));
    }
  }

  return (
    <Dialog open title={spec.title} onClose={() => (pending ? undefined : onClose())}>
      <form id={formId} onSubmit={submit} className="form-dialog" noValidate>
        {spec.intro ? <div className="form-intro">{spec.intro}</div> : null}
        {visible.map((field) => (
          <Field key={field.name} field={field} value={values[field.name]} values={values} error={errors[field.name]} onChange={(v) => set(field.name, v)} />
        ))}
        {formError ? (
          <p className="ui-error" role="alert">{formError}</p>
        ) : null}
        <div className="dialog-actions">
          <Button type="button" variant="secondary" onClick={onClose} disabled={pending}>
            Cancel
          </Button>
          <Button type="submit" variant={spec.destructive ? "destructive-solid" : "primary"} disabled={pending}>
            {pending ? spec.pendingLabel || "Saving" : spec.submitLabel || "Save"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function Field({
  field,
  value,
  values,
  error,
  onChange,
}: {
  field: FieldSpec;
  value: FormValues[string];
  values: FormValues;
  error?: string;
  onChange: (value: FormValues[string]) => void;
}) {
  const id = useId();
  const label = `${field.label}${field.required ? " (required)" : ""}`;
  const describedBy = [field.help ? `${id}-help` : null, error ? `${id}-error` : null].filter(Boolean).join(" ") || undefined;
  const extras = (
    <>
      {field.help ? <span className="muted small" id={`${id}-help`}>{field.help}</span> : null}
      {error ? <span className="ui-error" id={`${id}-error`}>{error}</span> : null}
    </>
  );
  const common = { id, name: field.name, "aria-invalid": error ? true : undefined, "aria-describedby": describedBy } as const;

  switch (field.type) {
    case "custom":
      return (
        <div>
          {field.render(String(value ?? ""), onChange, values)}
          {extras}
        </div>
      );
    case "person":
      return (
        <PersonPicker
          label={field.label}
          required={field.required}
          help={field.help}
          error={error}
          valueKey={field.valueKey}
          includeDeceased={field.includeDeceased}
          taken={field.taken}
          value={String(value ?? "")}
          onChange={onChange}
        />
      );
    case "people":
      return (
        <PersonPicker
          multiple
          label={field.label}
          required={field.required}
          help={field.help}
          error={error}
          valueKey={field.valueKey}
          includeDeceased={field.includeDeceased}
          extra={field.extra}
          taken={field.taken}
          value={Array.isArray(value) ? value : []}
          onChange={onChange}
        />
      );
    case "checkbox":
      return (
        <div className="ui-field">
          <label className="check" htmlFor={id}>
            <input {...common} type="checkbox" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} />
            {field.label}
          </label>
          {extras}
        </div>
      );
    case "select":
      return (
        <label className="ui-field" htmlFor={id}>
          {label}
          <SearchSelect {...common} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)}>
            {!field.required || !field.defaultValue ? <option value="">{field.placeholder || "Choose…"}</option> : null}
            {field.options.map((o) => (
              <option key={o.value} value={o.value}>{o.label}</option>
            ))}
          </SearchSelect>
          {extras}
        </label>
      );
    case "textarea":
      return (
        <label className="ui-field" htmlFor={id}>
          {label}
          <textarea {...common} rows={4} value={String(value ?? "")} maxLength={field.maxLength} placeholder={field.placeholder} onChange={(e) => onChange(e.target.value)} />
          {extras}
        </label>
      );
    case "money":
      return (
        <label className="ui-field" htmlFor={id}>
          {field.currency ? `${label} (${field.currency})` : label}
          <MoneyInput {...common} value={String(value ?? "")} onChange={onChange} />
          {extras}
        </label>
      );
    case "number":
      return (
        <label className="ui-field" htmlFor={id}>
          {label}
          <input
            {...common}
            type="number"
            inputMode="decimal"
            min={field.min}
            max={field.max}
            step={field.step ?? 1}
            value={String(value ?? "")}
            onChange={(e) => onChange(e.target.value)}
          />
          {extras}
        </label>
      );
    case "time":
    case "datetime":
      return (
        <label className="ui-field" htmlFor={id}>
          {label}
          <TimeInput {...common} type={field.type === "datetime" ? "datetime-local" : "time"} clockLabel={field.label} min={field.min} max={field.max}
            value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} />
          {extras}
        </label>
      );
    case "date":
      return (
        <label className="ui-field" htmlFor={id}>
          {label}
          <input
            {...common}
            type="date"
            min={field.min ?? DATE_MIN}
            max={field.max ?? dateMax()}
            value={String(value ?? "")}
            onChange={(e) => onChange(e.target.value)}
          />
          {extras}
        </label>
      );
    default:
      return (
        <label className="ui-field" htmlFor={id}>
          {label}
          <input
            {...common}
            type={field.type}
            autoComplete={field.type === "password" ? (/current/i.test(field.name) ? "current-password" : "new-password") : undefined}
            maxLength={field.maxLength}
            placeholder={field.placeholder}
            list={field.suggestions?.length ? `${id}-suggestions` : undefined}
            value={String(value ?? "")}
            onChange={(e) => onChange(e.target.value)}
          />
          {field.suggestions?.length ? (
            <datalist id={`${id}-suggestions`}>
              {field.suggestions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </datalist>
          ) : null}
          {extras}
        </label>
      );
  }
}

/** Read a string value from a form result. */
export function text(values: FormValues, name: string): string {
  const value = values[name];
  return typeof value === "string" ? value.trim() : "";
}

/** A string, or null when blank: for optional API fields. */
export function optional(values: FormValues, name: string): string | null {
  return text(values, name) || null;
}

export function list(values: FormValues, name: string): string[] {
  const value = values[name];
  return Array.isArray(value) ? value : [];
}

export function flag(values: FormValues, name: string): boolean {
  return values[name] === true;
}
