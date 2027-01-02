"use client";

/** The business workspace's record sections: customers and suppliers, contracts and projects. */
import { apiFetch } from "@/lib/api";
import { askForm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { Status } from "@/components/ui/Status";
import { formatDate, statusTone } from "@/lib/format";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { Detail, Act, label, call } from "./types";

/** Loads records to choose from; falls back to a typed ID when the list can't be read. */
async function recordField(name: string, fieldLabel: string, path: string, kind: "contact" | "document" | "task"): Promise<FieldSpec> {
  try {
    const list = await apiFetch<{ id: string; title?: string; display_name?: string }[]>(path, { token: getToken(), familyGroupId: getFamilyGroupId() });
    if (!Array.isArray(list)) throw new Error("not a list");
    return { name, label: fieldLabel, type: "select", placeholder: "None", options: list.map((row) => ({ value: row.id, label: (kind === "contact" ? row.display_name : row.title) || row.id })) };
  } catch {
    return { name, label: fieldLabel, type: "text", help: "The list could not be loaded. Paste an ID if you have one." };
  }
}

/** A dialog that writes, then reloads the workspace; errors stay in the dialog. */
function bizDialog(b: Detail, act: Act, title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, done?: string, destructive = false, intro?: string) {
  void askForm({
    title, submitLabel, fields, destructive, intro,
    onSubmit: async (v) => {
      await send(v);
      const fresh = await call<Detail>(`/${b.id}/`);
      act(async () => fresh, done);
    },
  });
}

export function PartiesSection({ b, act }: { b: Detail; act: Act }) {
  const canEdit = b.my_access.includes("edit:contracts");
  async function add() {
    const contact = await recordField("contact_id", "Directory contact", "/contacts/", "contact");
    bizDialog(b, act, "Add a customer or supplier", "Add party", [
      { name: "name", label: "Name", type: "text", required: true },
      { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "customer", options: ["customer", "supplier", "both"].map((k) => ({ value: k, label: label(k) })) },
      contact,
      ...(b.commercial_notes ? [{ name: "private_notes", label: "Private notes", type: "textarea" } as FieldSpec] : []),
    ], (v) => call(`/${b.id}/parties/`, "POST", {
      name: text(v, "name"), kind: text(v, "kind"), contact_id: text(v, "contact_id"), status: "active",
      ...(b.commercial_notes ? { private_notes: text(v, "private_notes") } : {}),
    }), "Party recorded. No invoice or payment was created.", false, "Phone numbers stay in the directory.");
  }
  return (
    <section aria-label="Parties">
      <h3>Customers and suppliers</h3>
      <div className="section-head">
        <p className="muted small">A name and, if you can see one, a contact from the directory.</p>
        {canEdit ? <Button type="button" variant="secondary" size="small" onClick={() => void add()}>Add a party</Button> : null}
      </div>
      {(b.parties || []).length ? (
        <ul className="plain-list">
          {(b.parties || []).map((p) => (
            <li key={p.id}>
              <span>
                <strong>{p.name}</strong> <span className="muted small">{p.kind_label}</span>
                {p.contact_id || p.private_notes ? <span className="muted small block">{[p.contact_id ? "Linked to a directory contact" : null, p.private_notes || null].filter(Boolean).join(" · ")}</span> : null}
              </span>
              <span className="cluster">
                <Status tone={statusTone(p.status)}>{label(p.status)}</Status>
                {canEdit && p.status === "active" ? (
                  <ActionMenu label={`Actions for ${p.name}`} actions={[
                    { label: "Mark inactive", onSelect: () => act(() => call<Detail>(`/${b.id}/parties/${p.id}/`, "PATCH", { status: "inactive" }).then(() => call<Detail>(`/${b.id}/`)), "Marked inactive.") },
                  ]} />
                ) : null}
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No customers or suppliers yet.</p>}
    </section>
  );
}

export function ContractsSection({ b, act }: { b: Detail; act: Act }) {
  const canEdit = b.my_access.includes("edit:contracts");
  const people = (b.members || []).map((m) => ({ value: m.username, label: m.username }));
  async function add() {
    const doc = await recordField("document_id", "Document", "/documents/", "document");
    bizDialog(b, act, "Record a contract", "Record contract", [
      { name: "title", label: "Title", type: "text", required: true },
      { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "customer", options: ["customer", "supplier", "other"].map((k) => ({ value: k, label: label(k) })) },
      { name: "party_id", label: "Party", type: "select", placeholder: "No party", options: (b.parties || []).map((p) => ({ value: p.id, label: p.name })) },
      { name: "starts_on", label: "Starts", type: "date" },
      { name: "ends_on", label: "Ends", type: "date" },
      { name: "value_reference", label: "Value", type: "text", placeholder: "For example, USD 12,000", help: "Written as text. Nothing is posted to Finance." },
      doc,
      { name: "owner", label: "Owner", type: "select", options: [{ value: "", label: "Nobody yet" }, ...people] },
    ], (v) => call(`/${b.id}/contracts/`, "POST", {
      title: text(v, "title"), kind: text(v, "kind"), party_id: text(v, "party_id") || null, starts_on: text(v, "starts_on"), ends_on: text(v, "ends_on"),
      value_reference: text(v, "value_reference"), document_id: text(v, "document_id") || null, owner: text(v, "owner") || null,
    }), "Contract recorded. It is not signed here and not posted to Finance.");
  }
  return (
    <section aria-label="Contracts">
      <h3>Contracts</h3>
      <div className="section-head">
        <p className="muted small">{b.commercial_note || "A contract record is not a signed legal instrument, and it is not posted to Finance."}</p>
        {canEdit ? <Button type="button" variant="secondary" size="small" onClick={() => void add()}>Record a contract</Button> : null}
      </div>
      {(b.contracts || []).length ? (
        <ul className="plain-list">
          {(b.contracts || []).map((c) => (
            <li key={c.id}>
              <span>
                <strong>{c.title}</strong> <span className="muted small">{c.kind_label}</span>
                <span className="muted small block">
                  {[c.party_name, c.value_reference, c.ends_on ? `Ends ${formatDate(c.ends_on)}` : null, c.owner, c.posted_to_finance ? null : "Not posted to Finance"].filter(Boolean).join(" · ")}
                </span>
              </span>
              <span className="cluster">
                <Status tone={statusTone(c.status)}>{label(c.status)}</Status>
                {canEdit && c.status !== "ended" ? (
                  <ActionMenu label={`Actions for ${c.title}`} actions={[
                    { label: "End contract", onSelect: () => act(() => call<Detail>(`/${b.id}/contracts/${c.id}/`, "PATCH", { status: "ended" }).then(() => call<Detail>(`/${b.id}/`)), "Contract ended.") },
                    { label: "Mark disputed", destructive: true, hidden: c.status === "disputed",
                      onSelect: () => bizDialog(b, act, `Dispute ${c.title}`, "Mark disputed", [{ name: "note", label: "What is disputed?", type: "textarea", required: true }],
                        (v) => call(`/${b.id}/contracts/${c.id}/`, "PATCH", { status: "disputed", note: text(v, "note") }), undefined, true) },
                  ]} />
                ) : null}
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="empty-line">No contracts recorded.</p>}
    </section>
  );
}

export function ProjectsSection({ b, act }: { b: Detail; act: Act }) {
  const canEdit = b.my_access.includes("edit:projects");
  const people = (b.members || []).map((m) => ({ value: m.username, label: m.username }));
  async function open() {
    const task = await recordField("task_id", "Existing task", "/tasks/", "task");
    bizDialog(b, act, "Open a project", "Open project", [
      { name: "name", label: "Project name", type: "text", required: true },
      { name: "lead", label: "Lead", type: "select", options: [{ value: "", label: "Nobody yet" }, ...people] },
      { name: "members", label: "Members", type: "text", placeholder: "Usernames, separated by commas", help: people.length ? `Workspace people: ${people.map((x) => x.value).join(", ")}.` : "Add people to the workspace first." },
      { name: "starts_on", label: "Starts", type: "date" },
      { name: "ends_on", label: "Ends", type: "date" },
      task,
    ], (v) => call(`/${b.id}/projects/`, "POST", {
      name: text(v, "name"), lead: text(v, "lead") || null, starts_on: text(v, "starts_on") || null, ends_on: text(v, "ends_on") || null,
      members: text(v, "members").split(",").map((s) => s.trim()).filter(Boolean), task_id: text(v, "task_id") || null,
    }), "Project opened.");
  }
  return (
    <section aria-label="Projects">
      <h3>Projects</h3>
      <div className="section-head">
        <p className="muted small">Completing a project does not close its milestones, and cancelling keeps the record.</p>
        {canEdit ? <Button type="button" variant="secondary" size="small" onClick={() => void open()}>Open a project</Button> : null}
      </div>
      {(b.projects || []).length ? (
        <div className="tenancies">
          {(b.projects || []).map((p) => {
            const live = canEdit && !["completed", "cancelled"].includes(p.status);
            return (
              <article key={p.id} className="tenancy" aria-label={`Project ${p.name}`}>
                <div className="section-head">
                  <h4 className="tenancy-name">{p.name} <span className="muted small">{[p.lead ? `Lead ${p.lead}` : null, p.members.length ? p.members.join(", ") : null].filter(Boolean).join(" · ")}</span></h4>
                  <span className="cluster">
                    <Status tone={statusTone(p.status)}>{label(p.status)}</Status>
                    {live ? (
                      <ActionMenu label={`Actions for ${p.name}`} actions={[
                        { label: "Add a milestone", onSelect: () => bizDialog(b, act, `Add a milestone to ${p.name}`, "Add milestone", [
                          { name: "name", label: "Milestone", type: "text", required: true },
                          { name: "due_on", label: "Due", type: "date" },
                        ], (v) => call(`/${b.id}/projects/${p.id}/milestones/`, "POST", { name: text(v, "name"), due_on: text(v, "due_on") })) },
                        { label: "Complete project", onSelect: () => bizDialog(b, act, `Complete ${p.name}`, "Complete", [{ name: "note", label: "Note on completion", type: "textarea", required: true }],
                          (v) => call(`/${b.id}/projects/${p.id}/`, "PATCH", { status: "completed", note: text(v, "note") })) },
                        { label: "Cancel project", destructive: true, onSelect: () => bizDialog(b, act, `Cancel ${p.name}`, "Cancel project", [{ name: "reason", label: "Why cancel it?", type: "textarea", required: true }],
                          (v) => call(`/${b.id}/projects/${p.id}/`, "PATCH", { status: "cancelled", reason: text(v, "reason") }), undefined, true) },
                      ]} />
                    ) : null}
                  </span>
                </div>
                {p.completion_note || p.cancel_reason || p.task_id ? (
                  <p className="muted small">{[p.task_id ? "Linked to a task" : null, p.completion_note, p.cancel_reason].filter(Boolean).join(" · ")}</p>
                ) : null}
                {p.milestones.length ? (
                  <ul className="plain-list" aria-label={`Milestones for ${p.name}`}>
                    {p.milestones.map((m) => (
                      <li key={m.id}>
                        <span>{m.name}{m.due_on ? <span className="muted small"> · due {formatDate(m.due_on)}</span> : null}</span>
                        <span className="cluster">
                          <Status tone={m.status === "done" ? "success" : "neutral"}>{label(m.status)}</Status>
                          {canEdit && m.status === "open" ? (
                            <Button type="button" size="small" variant="quiet" onClick={() => act(() => call(`/${b.id}/projects/${p.id}/milestones/${m.id}/`, "PATCH", { status: "done" }).then(() => call<Detail>(`/${b.id}/`)), "Milestone done.")}>Mark done</Button>
                          ) : null}
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : <p className="empty-line">No milestones.</p>}
                {p.history.length ? (
                  <details className="history">
                    <summary>Project history</summary>
                    <ul className="plain-list">{p.history.map((h, n) => <li key={n} className="muted small">{h.by || "system"} · {label(h.action)}{h.note ? ` · ${h.note}` : ""}</li>)}</ul>
                  </details>
                ) : null}
              </article>
            );
          })}
        </div>
      ) : <p className="empty-line">No projects yet.</p>}
    </section>
  );
}

