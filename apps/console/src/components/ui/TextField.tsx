"use client";

import { useState, type InputHTMLAttributes } from "react";
import { Eye, EyeOff } from "lucide-react";
import { TimeInput } from "./TimeInput";

export function TextField({
  label,
  error,
  id,
  reveal,
  type,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string; error?: string | null; reveal?: boolean }) {
  const [shown, setShown] = useState(false);
  const fieldId = id || props.name || label.replace(/\s+/g, "-").toLowerCase();
  const canReveal = Boolean(reveal && type === "password");
  const inputType = canReveal && shown ? "text" : type;
  const input = type === "time" || type === "datetime-local" ? (
    <TimeInput id={fieldId} type={type === "time" ? "time" : "datetime-local"} clockLabel={label} aria-invalid={error ? true : undefined} aria-describedby={error ? `${fieldId}-error` : undefined} {...props} />
  ) : (
    <input
      id={fieldId}
      type={inputType}
      aria-invalid={error ? true : undefined}
      aria-describedby={error ? `${fieldId}-error` : undefined}
      {...props}
    />
  );
  return (
    <label className="ui-field" htmlFor={fieldId}>
      {label}
      {canReveal ? (
        <span className="ui-field-control">
          {input}
          <button
            type="button"
            className="ui-reveal"
            aria-label={shown ? "Hide password" : "Show password"}
            aria-pressed={shown}
            onClick={() => setShown((value) => !value)}
          >
            {shown ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
          </button>
        </span>
      ) : input}
      {error ? <span className="ui-error" id={`${fieldId}-error`}>{error}</span> : null}
    </label>
  );
}
