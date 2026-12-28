"use client";

/**
 * Deleting money records: the request (what goes, who must approve), the list of requests
 * with their state, and "Recently deleted" with Restore. The server does the checks; this only asks and shows.
 */
import React from "react";
import { askConfirm, askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { text, type FieldSpec } from "@/components/ui/FormDialog";
import { type Act, send } from "./lib";

export type TargetType = "account" | "book" | "investment" | "budget" | "plan";

type Change = {
  id: string; kind: string; kind_label: string; target_label: string; name: string; reason: string; status: string; status_label: string;
  days_left: number | null; impact: string | null;
  you: { asked: boolean; approve: boolean; withdraw: boolean; restore: boolean };
};
type Preview = {
  notice?: string | null; approvers: { id: string; name: string }[]; console_approves: boolean; private_book: boolean; blockers?: string[]; impact?: string;
};

/** Ask to delete. Shows what would go, or what must be settled first. */
export async function askDelete(targetType: TargetType, targetId: string, name: string, done: Act): Promise<void> {
  let p: Preview;
  try {
    p = await send<Preview>(`/changes/preview/?kind=delete&target_type=${targetType}&target_id=${targetId}`, "GET");
  } catch (err) {
    await askConfirm(err instanceof Error ? err.message : "That can't be asked for.", { title: name, confirmLabel: "OK" });
    return;
  }
  if (p.blockers?.length) {
    await askConfirm(`Settle these first:\n${p.blockers.join("\n")}`, { title: `Not yet: ${name}`, confirmLabel: "OK" });
    return;
  }
  const fields: FieldSpec[] = [];
  if (p.approvers.length > 1) {
    fields.push({ name: "approver", label: "Who else approves?", type: "select", required: true, options: p.approvers.map((a) => ({ value: a.id, label: a.name })) });
  }
  fields.push({ name: "reason", label: "Why?", type: "textarea", required: true });
  const who = [p.console_approves ? "the console" : null, p.approvers.length === 1 ? p.approvers[0].name : null].filter(Boolean).join(" and ");
  await askForm({
    title: `Delete ${name}?`,
    intro: [p.impact, who ? `Needs ${who}.` : null, p.notice].filter(Boolean).join(" "),
    submitLabel: "Ask to delete", destructive: true, fields,
    onSubmit: async (v) => {
      await send("/changes/", "POST", { kind: "delete", target_type: targetType, target_id: targetId, reason: text(v, "reason"),
        approver_id: text(v, "approver") || p.approvers[0]?.id });
      await done(async () => undefined, "Asked. You'll be told when it's answered.");
    },
  });
}

/** Plain edits that move no money: no approval, recorded in the book's history. */
export async function askEdit(targetType: "account" | "budget" | "plan", targetId: string, current: { name: string; notes?: string }, done: Act): Promise<void> {
  const fields: FieldSpec[] = [{ name: "name", label: "Name", type: "text", required: true, defaultValue: current.name }];
  if (targetType !== "plan") fields.push({ name: "notes", label: "Notes (optional)", type: "textarea", defaultValue: current.notes || "" });
  await askForm({
    title: `Edit ${current.name}`, submitLabel: "Save", fields, intro: "Names and notes only. Nothing about the money changes.",
    onSubmit: async (v) => {
      await send("/changes/edit/", "POST", { target_type: targetType, target_id: targetId, name: text(v, "name"), ...(targetType !== "plan" ? { notes: text(v, "notes") } : {}) });
      await done(async () => undefined, "Saved");
    },
  });
}

/** Requests waiting or just answered, or (deleted) what can still be restored. */
export function ChangesPanel({ deleted, book, onChanged }: { deleted?: boolean; book?: string; onChanged?: () => void }) {
  const [rows, setRows] = React.useState<Change[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const load = React.useCallback(() => send<Change[]>(`/changes/?scope=${deleted ? "deleted" : "open"}${book ? `&book=${book}` : ""}`, "GET")
    .then((found) => { setRows(found); setError(null); })
    .catch(() => setError(deleted ? "What was deleted couldn't be loaded. Try again." : "Requests to delete couldn't be loaded. Try again.")), [deleted, book]);
  React.useEffect(() => { void load(); }, [load]);
  if (!rows.length) return error ? <p className="muted" role="alert">{error}</p> : null;

  async function act(c: Change, action: "withdraw" | "restore" | "approve" | "reject") {
    const sure = action === "restore" ? "Bring it back?" : action === "withdraw" ? "Withdraw the request?" : action === "reject" ? "Reject the request?" : "Approve the request?";
    const finish = async (reason: string) => {
      await send(`/changes/${c.id}/${action}/`, "POST", { reason });
      setError(null);
      await load();
      onChanged?.();
    };
    if (action === "reject") {  // a reason is needed, and is asked for
      await askForm({ title: sure, intro: c.name, submitLabel: "Reject", destructive: true,
        fields: [{ name: "reason", label: "Why?", type: "textarea", required: true }], onSubmit: async (v) => finish(text(v, "reason")) });
      return;
    }
    if (!(await askConfirm(c.name, { title: sure, confirmLabel: action[0].toUpperCase() + action.slice(1), destructive: action === "withdraw" }))) return;
    try {
      await finish("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not do that.");
    }
  }

  return (
    <section aria-label={deleted ? "Recently deleted" : "Requests to delete"} style={{ marginTop: 16 }}>
      <h3>{deleted ? "Recently deleted" : "Requests to delete"}</h3>
      {error ? <p role="alert" className="notice notice-error">{error}</p> : null}
      {rows.map((c) => (
        <div key={c.id} className="row" style={{ padding: "8px 0", borderTop: "1px solid var(--line)" }}>
          <div><strong>{`${c.kind_label} ${c.target_label.toLowerCase()}: ${c.name}`}</strong></div>
          <div className="muted small">{deleted && c.days_left != null ? `${c.status_label}, ${c.days_left} days to restore` : c.status_label}</div>
          {c.impact ? <div className="muted small">{c.impact}</div> : null}
          {c.reason ? <div className="muted small">{`Why: ${c.reason}`}</div> : null}
          <div className="cluster">
            {c.you.approve ? <Button type="button" size="small" onClick={() => void act(c, "approve")}>Approve</Button> : null}
            {c.you.approve ? <Button type="button" size="small" variant="secondary" onClick={() => void act(c, "reject")}>Reject</Button> : null}
            {c.you.withdraw ? <Button type="button" size="small" variant="secondary" onClick={() => void act(c, "withdraw")}>Withdraw</Button> : null}
            {c.you.restore ? <Button type="button" size="small" onClick={() => void act(c, "restore")}>Restore</Button> : null}
          </div>
        </div>
      ))}
    </section>
  );
}
