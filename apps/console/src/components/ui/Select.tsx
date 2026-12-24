import type { SelectHTMLAttributes, ReactNode } from "react";
import { SearchSelect } from "@/components/ui/SearchSelect";

export function Select({
  label,
  error,
  id,
  children,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement> & { label: string; error?: string | null; children: ReactNode }) {
  const fieldId = id || props.name || label.replace(/\s+/g, "-").toLowerCase();
  return (
    <label className="ui-field" htmlFor={fieldId}>
      {label}
      <SearchSelect id={fieldId} aria-invalid={error ? true : undefined} aria-describedby={error ? `${fieldId}-error` : undefined} {...props}>
        {children}
      </SearchSelect>
      {error ? <span className="ui-error" id={`${fieldId}-error`}>{error}</span> : null}
    </label>
  );
}
