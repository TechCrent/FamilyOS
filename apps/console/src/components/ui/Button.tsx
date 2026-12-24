import type { ButtonHTMLAttributes, ReactNode } from "react";

/**
 * primary: the one main action in a view (green).
 * secondary: neutral border.
 * quiet: text only.
 * destructive: danger outline, for Cancel / Remove / Withdraw / Revoke on a page.
 * destructive-solid: danger fill, for the confirm button inside a destructive dialog.
 */
type Variant = "primary" | "secondary" | "quiet" | "destructive" | "destructive-solid";

const CLASS: Record<Variant, string> = {
  primary: "",
  secondary: "secondary",
  quiet: "quiet",
  destructive: "destructive",
  "destructive-solid": "destructive solid",
};

export function Button({
  variant = "primary",
  size,
  className,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "small"; children: ReactNode }) {
  return (
    <button className={["ui-btn", CLASS[variant], size === "small" ? "small" : "", className].filter(Boolean).join(" ")} {...props}>
      {children}
    </button>
  );
}
