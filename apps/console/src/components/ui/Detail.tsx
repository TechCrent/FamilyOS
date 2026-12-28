import type { ReactNode } from "react";
import { Status } from "./Status";
import { labelFor, statusTone } from "@/lib/format";

/** Title, status, one primary action, and a menu for the rest (F.6). */
export function DetailHeader({
  title,
  subtitle,
  status,
  tone,
  statusLabel,
  primary,
  menu,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  status?: string | null;
  /** When the colour depends on more than the status, such as a late task. */
  tone?: "danger" | "neutral" | "warning" | "success";
  statusLabel?: string | null;
  primary?: ReactNode;
  menu?: ReactNode;
}) {
  return (
    <div className="detail-header">
      <div className="detail-heading">
        <h2>{title}</h2>
        {subtitle ? <p className="muted">{subtitle}</p> : null}
        {status ? <Status tone={tone ?? statusTone(status)} asOnHome={Boolean(tone)}>{statusLabel || labelFor(status)}</Status> : null}
      </div>
      {primary || menu ? (
        <div className="detail-actions">
          {primary}
          {menu}
        </div>
      ) : null}
    </div>
  );
}

/** A titled block inside a record. With nothing in it, it says so in one line (F.6). */
export function DetailSection({
  title,
  action,
  empty,
  isEmpty,
  children,
}: {
  title: string;
  action?: ReactNode;
  empty?: ReactNode;
  isEmpty?: boolean;
  children?: ReactNode;
}) {
  return (
    <section className="detail-section">
      <div className="detail-section-head">
        <h3>{title}</h3>
        {action}
      </div>
      {isEmpty ? <p className="empty-line">{empty || "Nothing here yet."}</p> : children}
    </section>
  );
}

/** Label/value pairs. Blank values are left out rather than shown as dashes. */
export function Facts({ items }: { items: [string, ReactNode | null | undefined | false][] }) {
  const shown = items.filter(([, value]) => value !== null && value !== undefined && value !== false && value !== "");
  if (shown.length === 0) return null;
  return (
    <dl className="facts">
      {shown.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}
