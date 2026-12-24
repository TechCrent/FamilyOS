import type { TextareaHTMLAttributes } from "react";

export function TextArea({
  label,
  error,
  id,
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement> & { label: string; error?: string | null }) {
  const fieldId = id || props.name || label.replace(/\s+/g, "-").toLowerCase();
  return (
    <label className="ui-field" htmlFor={fieldId}>
      {label}
      <textarea id={fieldId} aria-invalid={error ? true : undefined} aria-describedby={error ? `${fieldId}-error` : undefined} {...props} />
      {error ? <span className="ui-error" id={`${fieldId}-error`}>{error}</span> : null}
    </label>
  );
}
