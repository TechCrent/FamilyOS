"use client";

/** Circle → Requests: family members asking to bring someone into the Circle, or
 * to take someone out. The console decides each one; approving an invite makes the account, and the invited phone
 * signs in by itself. */
import { useCallback, useEffect, useState } from "react";
import { askConfirm, askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { text } from "@/components/ui/FormDialog";
import { LoadState } from "@/components/ui/LoadState";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { formatDate } from "@/lib/format";
import { circle } from "../lib";

type CircleRequest = {
  id: string;
  kind: "invite" | "removal";
  name: string;
  requested_by: string;
  created_at: string;
  expired: boolean;
  opened: boolean;
  opened_on: string;
  phone: string;
  note: string;
  reason: string;
  date_of_birth: string | null;
  types: { id: string; name: string }[];
};

type MemberType = { id: string; name: string; retired: boolean };

/** A first guess at a username from a full name: "Kofi Mensah" becomes "kofi.mensah". */
function suggestUsername(name: string): string {
  return name.trim().toLowerCase().replace(/[^a-z0-9]+/g, ".").replace(/^\.+|\.+$/g, "");
}

export default function CircleRequestsPage() {
  const [rows, setRows] = useState<CircleRequest[] | null>(null);
  const [types, setTypes] = useState<MemberType[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const load = useCallback(() => circle<CircleRequest[]>("/requests/").then(setRows).catch((e: Error) => setError(e.message)), []);
  useEffect(() => {
    void load();
    circle<MemberType[]>("/types/").then((t) => setTypes(t.filter((x) => !x.retired))).catch(() => setTypes([]));
  }, [load]);

  const decide = async (r: CircleRequest, body: Record<string, unknown>, message: string) => {
    await circle(`/requests/${r.id}/decide/`, "POST", body);
    setDone(message);
    await load();
  };

  function approveInvite(r: CircleRequest) {
    void askForm({
      title: `Approve ${r.name}`,
      intro: r.opened ? `Their phone (${r.opened_on || "a phone"}) is waiting. It signs in once you approve.` : "No phone has scanned the invite yet. Once one signs in, approve it under Security, Devices.",
      submitLabel: "Approve and make the account",
      fields: [
        { name: "username", label: "Username", type: "text", required: true, defaultValue: suggestUsername(r.name) },
        { name: "date_of_birth", label: "Date of birth", type: "date", required: true, defaultValue: r.date_of_birth || "" },
        { name: "type", label: "Member type", type: "select", required: true, defaultValue: r.types[0]?.id || "",
          options: types.map((t) => ({ value: t.id, label: t.name })) },
      ],
      onSubmit: async (v) => {
        await decide(r, { approve: true, username: text(v, "username"), date_of_birth: text(v, "date_of_birth"), types: [text(v, "type")] },
          `${r.name} is in the Circle.`);
      },
    });
  }

  async function approveRemoval(r: CircleRequest) {
    const ok = await askConfirm(`${r.name} loses everything shared with them and is signed out everywhere.`,
      { title: `Remove ${r.name}`, confirmLabel: "Remove", destructive: true });
    if (ok) await decide(r, { approve: true }, `${r.name} was removed from the Circle.`).catch((e: Error) => setError(e.message));
  }

  function refuse(r: CircleRequest) {
    void askForm({
      title: r.kind === "invite" ? `Refuse inviting ${r.name}` : `Keep ${r.name}`,
      intro: `${r.requested_by} is told.`,
      submitLabel: "Refuse",
      destructive: true,
      fields: [{ name: "note", label: "Note for them (optional)", type: "textarea" }],
      onSubmit: async (v) => {
        await decide(r, { approve: false, note: text(v, "note") }, "Refused.");
      },
    });
  }

  const invites = (rows || []).filter((r) => r.kind === "invite");
  const removals = (rows || []).filter((r) => r.kind === "removal");

  return (
    <div>
      <PageHeader title="Requests" intro="Family members asking to bring someone into the Circle, or to take someone out." />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {done ? <Notice onDismiss={() => setDone(null)}>{done}</Notice> : null}
      {!rows ? <LoadState label="Loading" /> : !rows.length ? <p className="empty-line">Nothing waiting.</p> : (
        <>
          {invites.length ? (
            <section>
              <h2>Invites</h2>
              <table className="ui-table">
                <thead><tr><th>Who</th><th>Asked by</th><th>Type</th><th>Phone</th><th>Asked</th><th /></tr></thead>
                <tbody>
                  {invites.map((r) => (
                    <tr key={r.id}>
                      <td><strong>{r.name}</strong>{r.note ? <div className="muted small">{r.note}</div> : null}{r.phone ? <div className="muted small">{r.phone}</div> : null}</td>
                      <td>{r.requested_by}</td>
                      <td>{r.types.map((t) => t.name).join(", ") || <span className="muted">-</span>}</td>
                      <td>{r.expired ? <span className="muted">Expired</span> : r.opened ? r.opened_on || "Scanned" : <span className="muted">Not scanned yet</span>}</td>
                      <td>{formatDate(r.created_at)}</td>
                      <td style={{ whiteSpace: "nowrap" }}>
                        {!r.expired ? <Button type="button" size="small" onClick={() => approveInvite(r)}>Approve</Button> : null}{" "}
                        <Button type="button" size="small" variant="quiet" onClick={() => refuse(r)}>Refuse</Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          ) : null}
          {removals.length ? (
            <section>
              <h2>Removals</h2>
              <table className="ui-table">
                <thead><tr><th>Who</th><th>Asked by</th><th>Why</th><th>Asked</th><th /></tr></thead>
                <tbody>
                  {removals.map((r) => (
                    <tr key={r.id}>
                      <td><strong>{r.name}</strong></td>
                      <td>{r.requested_by}</td>
                      <td>{r.reason}</td>
                      <td>{formatDate(r.created_at)}</td>
                      <td style={{ whiteSpace: "nowrap" }}>
                        <Button type="button" size="small" onClick={() => void approveRemoval(r)}>Remove</Button>{" "}
                        <Button type="button" size="small" variant="quiet" onClick={() => refuse(r)}>Keep</Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          ) : null}
        </>
      )}
    </div>
  );
}
