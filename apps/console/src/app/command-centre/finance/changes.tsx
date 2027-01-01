"use client";

/**
 * Deleting and correcting money records: the request (what goes, who must approve), the list of requests
 * with their state, and "Recently deleted" with Restore. The server does the checks; this only asks and shows.
 */
import React from "react";
import { askConfirm, askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { ownerAlone } from "@/lib/place";
import { type Act, send } from "./lib";

export type TargetType = "account" | "book" | "investment" | "budget" | "plan" | "transaction" | "opening_balance" | "debt" | "debt_repayment";

type Change = {
  id: string; kind: string; kind_label: string; target_label: string; name: string; reason: string; status: string; status_label: string;
  days_left: number | null; impact: string | null; rows: { label: string; before: string; after: string }[];
  you: { asked: boolean; approve: boolean; withdraw: boolean; restore: boolean };
};
type Preview = {
  notice?: string | null; approvers: { id: string; name: string }[]; console_approves: boolean; private_book: boolean;
  /** Your own private book: nobody else is asked. Older servers don't send it. */
  owner_alone?: boolean; blockers?: string[]; impact?: string;
  fields?: { key: string; label: string; kind: string; value: string | null; options?: { id: string; name: string }[] }[];
};

/** Ask to delete or correct. Shows what would go, or what must be settled first. */
export async function askChange(kind: "delete" | "correct", targetType: TargetType, targetId: string, name: string, done: Act,
  /** Family debt: what is asked (let_go, cancel or undo), with the words for its form. There are no figures to type. */
  opts?: { action: string; title: string }): Promise<void> {
  let p: Preview;
  try {
    p = await send<Preview>(`/changes/preview/?kind=${kind}&target_type=${targetType}&target_id=${targetId}`, "GET");
  } catch (err) {
    await askConfirm(err instanceof Error ? err.message : "That can't be asked for.", { title: name, confirmLabel: "OK" });
    return;
  }
  if (kind === "delete" && p.blockers?.length) {
    await askConfirm(`Settle these first:\n${p.blockers.join("\n")}`, { title: `Not yet: ${name}`, confirmLabel: "OK" });
    return;
  }
  const fields: FieldSpec[] = [];
  for (const f of p.fields || []) {
    if (f.kind === "money") fields.push({ name: f.key, label: f.label, type: "money", defaultValue: f.value ?? "" });
    else if (f.kind === "date") fields.push({ name: f.key, label: f.label, type: "date", defaultValue: f.value ?? "" });
    else if (f.options) fields.push({ name: f.key, label: f.label, type: "select", defaultValue: f.value ?? "", options: f.options.map((o) => ({ value: o.id, label: o.name })) });
  }
  const alone = ownerAlone(p);
  if (!alone && p.approvers.length > 1) {
    fields.push({ name: "approver", label: "Who else approves?", type: "select", required: true, options: p.approvers.map((a) => ({ value: a.id, label: a.name })) });
  }
  fields.push({ name: "reason", label: "Why?", type: "textarea", required: true });
  const who = alone ? "" : [p.console_approves ? "the console" : null, p.approvers.length === 1 ? p.approvers[0].name : null].filter(Boolean).join(" and ");
  await askForm({
    title: opts?.title || (kind === "delete" ? `Delete ${name}?` : `Correct figures: ${name}`),
    intro: [kind === "delete" ? p.impact : alone ? "It is your own private book, so nobody else needs to agree." : opts ? "The approver sees what changes before they answer." : "The approver sees the old and new figures side by side.", who ? `Needs ${who}.` : null, p.notice].filter(Boolean).join(" "),
    submitLabel: opts ? "Ask for approval" : alone ? (kind === "delete" ? "Delete" : "Save the change") : kind === "delete" ? "Ask to delete" : "Ask for the change", destructive: kind === "delete" || Boolean(opts), fields,
    onSubmit: async (v) => {
      const changes: Record<string, string> = {};
      for (const f of p.fields || []) {
        const now = text(v, f.key);
        if (now && now !== (f.value ?? "")) changes[f.key] = now;
      }
      if (opts) changes.action = opts.action;
      await send("/changes/", "POST", { kind, target_type: targetType, target_id: targetId, reason: text(v, "reason"),
        approver_id: alone ? undefined : text(v, "approver") || p.approvers[0]?.id, changes: kind === "correct" ? changes : undefined });
      await done(async () => undefined, alone ? "Done." : "Asked. You'll be told when it's answered.");
    },
  });
}

/** Plain edits that move no money: no approval, recorded in the book's history. */
export async function askEdit(targetType: "account" | "budget" | "plan", targetId: string, current: { name: string; notes?: string }, done: Act,
  /** More to ask and save with it (an account's bank and charges). */
  extra?: { fields: FieldSpec[]; save: (v: FormValues) => Promise<unknown> }): Promise<void> {
  const fields: FieldSpec[] = [{ name: "name", label: "Name", type: "text", required: true, defaultValue: current.name }];
  if (targetType !== "plan") fields.push({ name: "notes", label: "Notes (optional)", type: "textarea", defaultValue: current.notes || "" });
  if (extra) fields.push(...extra.fields);
  await askForm({
    title: `Edit ${current.name}`, submitLabel: "Save", fields, intro: "Names and notes only. Nothing about the money changes.",
    onSubmit: async (v) => {
      if (extra) await extra.save(v); // it checks what was typed first, so a mistake saves nothing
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
    .catch(() => setError(deleted ? "What was deleted couldn't be loaded. Try again." : "Requests to delete or correct couldn't be loaded. Try again.")), [deleted, book]);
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
    <section aria-label={deleted ? "Recently deleted" : "Requests to delete or correct"} style={{ marginTop: 16 }}>
      <h3>{deleted ? "Recently deleted" : "Requests to delete or correct"}</h3>
      {error ? <p role="alert" className="notice notice-error">{error}</p> : null}
      {rows.map((c) => (
        <div key={c.id} className="row" style={{ padding: "8px 0", borderTop: "1px solid var(--line)" }}>
          <div><strong>{`${c.kind_label} ${c.target_label.toLowerCase()}: ${c.name}`}</strong></div>
          <div className="muted small">{deleted && c.days_left != null ? `${c.status_label}, ${c.days_left} days to restore` : c.status_label}</div>
          {c.impact ? <div className="muted small">{c.impact}</div> : null}
          {c.rows.map((x) => <div key={x.label} className="muted small">{`${x.label}: ${x.before} to ${x.after}`}</div>)}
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
