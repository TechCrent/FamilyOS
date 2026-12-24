import type { InputHTMLAttributes } from "react";

export function Checkbox({
  label,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string }) {
  return (
    <label className="ui-field" style={{ flexDirection: "row", alignItems: "center" }}>
      <input type="checkbox" {...props} />
      {label}
    </label>
  );
}
