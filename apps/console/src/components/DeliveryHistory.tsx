"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { getFamilyGroupId } from "@/lib/session";
import { DEPARTMENT_LABELS } from "./shell/navigation";

type Delivery = { id: string; at: string; channel: string; status: string; error: string; to: string; department: string; preview: string };

const CHANNEL: Record<string, string> = { in_app: "In the app", email: "Email", push: "Phone" };
const STATUS: Record<string, string> = {
  delivered: "Delivered", sent: "Sent", queued: "Waiting to send", retrying: "Trying again", failed: "Failed",
  skipped_preference: "Switched off by them", skipped_no_contact: "No phone or email on file",
};

/** What was sent to whom, by which channel, and whether it arrived (Batch 9.7). Never a notice's contents. */
export function DeliveryHistory() {
  const [rows, setRows] = useState<Delivery[] | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    apiFetch<Delivery[]>("/notifications/deliveries/", { familyGroupId: getFamilyGroupId() }).then(setRows).catch(() => setRows([]));
  }, [open]);
  return (
    <details className="who-can-see" onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary>Delivery history</summary>
      <p className="muted">The last 200 deliveries. Only the area and the lock-screen line are shown, never what a notice said.</p>
      {rows === null ? <p className="muted" role="status">Loading</p> : rows.length ? (
        <ul>
          {rows.map((d) => (
            <li key={d.id}>
              <span>{d.to} · {DEPARTMENT_LABELS[d.department] || d.department} · {d.preview}</span>
              <span>{CHANNEL[d.channel] || d.channel} · {STATUS[d.status] || d.status}{d.error ? ` (${d.error})` : ""} · {formatDateTime(d.at)}</span>
            </li>
          ))}
        </ul>
      ) : <p className="muted">Nothing sent yet.</p>}
    </details>
  );
}
