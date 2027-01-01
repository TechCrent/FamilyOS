"use client";

// Roles, defined and granted from the console.
// Every change asks for the console password and a reason, is recorded, and the member is told.

import { useCallback, useEffect, useMemo, useState } from "react";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { DetailHeader, DetailSection, Facts } from "@/components/ui/Detail";
import { text, type FieldSpec } from "@/components/ui/FormDialog";
import { ListDetail, useOpenRecord } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { RecordList } from "@/components/ui/RecordList";
import { formatDate } from "@/lib/format";
import { api, apiPost, errorMessage } from "@/lib/useApi";
import { Part, Split } from "@/components/ui/Split";
import { addEach, usePersonNames } from "@/lib/addMany";

type Power = { code: string; name: string; department: string; sensitive: boolean };
type Holder = { id: string; username: string; name: string; since: string; until: string | null; reason: string; granted_by: string | null };
type Role = { id: string; code: string; name: string; description: string; permissions: string[]; sensitive: string[]; holders: Holder[] };
type Payload = { roles: Role[]; catalogue: Power[] };

const confirmFields: FieldSpec[] = [
  { name: "reason", label: "Why?", type: "textarea", required: true, help: "Recorded with the change, and told to the people it affects." },
  { name: "password", label: "Your password", type: "password", required: true },
];

export default function RolesPage() {
  const personName = usePersonNames("username");
  const [data, setData] = useState<Payload | null>(null);
  const [openId, setOpenId] = useOpenRecord();
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [editing, setEditing] = useState<string[] | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await api<Payload>("/authz/roles/"));
      setError(null);
    } catch (err) {
      setError(errorMessage(err, "Couldn't load the roles."));
    }
  }, []);
  useEffect(() => void load(), [load]);

  const selected = data?.roles.find((r) => r.id === openId) || null;
  useEffect(() => setEditing(null), [openId]);
  const byCode = useMemo(() => new Map((data?.catalogue || []).map((p) => [p.code, p])), [data]);
  const departments = useMemo(() => {
    const groups = new Map<string, Power[]>();
    for (const p of data?.catalogue || []) groups.set(p.department, [...(groups.get(p.department) || []), p]);
    return [...groups.entries()];
  }, [data]);

  async function done(message: string) {
    setNotice(message);
    await load();
  }

  function newRole() {
    void askForm({
      title: "New role",
      intro: "Name the role, then choose its powers on the next screen.",
      submitLabel: "Create role",
      fields: [
        { name: "name", label: "Name", type: "text", required: true, placeholder: "e.g. Records keeper" },
        { name: "description", label: "What it's for", type: "textarea" },
        { name: "permission", label: "First power", type: "select", required: true, options: (data?.catalogue || []).map((p) => ({ value: p.code, label: `${p.department} · ${p.name}` })) },
        ...confirmFields,
      ],
      onSubmit: async (v) => {
        const role = await apiPost<Role>("/authz/roles/", { name: text(v, "name"), description: text(v, "description"), permissions: [text(v, "permission")], reason: text(v, "reason"), password: text(v, "password") });
        await done(`Role "${role.name}" created.`);
        setOpenId(role.id);
      },
    });
  }

  function savePowers(role: Role, codes: string[]) {
    void askForm({
      title: `Change the powers of "${role.name}"`,
      intro: role.holders.length ? `${role.holders.length} ${role.holders.length === 1 ? "person holds" : "people hold"} this role; they'll be told.` : undefined,
      submitLabel: "Save powers",
      fields: confirmFields,
      onSubmit: async (v) => {
        await apiPost(`/authz/roles/${role.id}/`, { permissions: codes, reason: text(v, "reason"), password: text(v, "password") }, "PATCH");
        setEditing(null);
        await done("Powers saved.");
      },
    });
  }

  function give(role: Role) {
    void askForm({
      title: `Give "${role.name}"`,
      intro: role.sensitive.length ? "This role holds sensitive powers. It can't go to a child." : undefined,
      submitLabel: "Give role",
      fields: [
        { name: "usernames", label: "Family members", type: "people", required: true, valueKey: "username", taken: role.holders.map((h) => h.username) },
        { name: "until", label: "Until", type: "date", help: "Optional. Leave empty to keep it until it's taken away." },
        ...confirmFields,
      ],
      onSubmit: async (v) => {
        try {
          await addEach("usernames", Array.isArray(v.usernames) ? v.usernames : [], personName, (username) =>
            apiPost(`/authz/roles/${role.id}/grant/`, { username, until: text(v, "until") || undefined, reason: text(v, "reason"), password: text(v, "password") }));
        } catch (failure) {
          await load();
          throw failure;
        }
        await done("Role given. They've been told.");
      },
    });
  }

  function takeAway(role: Role, h: Holder) {
    void askForm({
      title: `Take "${role.name}" from ${h.name}`,
      submitLabel: "Take away",
      destructive: true,
      fields: confirmFields,
      onSubmit: async (v) => {
        await apiPost(`/authz/roles/${role.id}/holders/${h.id}/revoke/`, { reason: text(v, "reason"), password: text(v, "password") });
        await done("Role taken away. They've been told.");
      },
    });
  }

  function remove(role: Role) {
    void askForm({
      title: `Remove the role "${role.name}"`,
      submitLabel: "Remove role",
      destructive: true,
      fields: confirmFields,
      onSubmit: async (v) => {
        await apiPost(`/authz/roles/${role.id}/`, { reason: text(v, "reason"), password: text(v, "password") }, "DELETE");
        setOpenId(null);
        await done("Role removed.");
      },
    });
  }

  return (
    <div>
      <PageHeader
        title="Roles"
        intro="Define the family's roles and give them to named members."
        note="Sensitive powers (legal holds, disposal, emergency access, safeguarding, education support) are in no role until you add them, and never go to a child."
        action={data ? <Button onClick={newRole}>New role</Button> : null}
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}
      {!data && !error ? <LoadState label="Loading roles" /> : null}
      {data ? (
        <ListDetail
          open={Boolean(openId)}
          onBack={() => setOpenId(null)}
          crumb={data.roles.find((r) => r.id === openId)?.name}
          placeholder="Choose a role to see its powers and who holds it."
          list={
            <RecordList
              label="Roles"
              selectedId={openId}
              onOpen={setOpenId}
              empty="No roles yet."
              items={data.roles.map((r) => ({
                id: r.id,
                title: r.name,
                facts: [`${r.permissions.length} ${r.permissions.length === 1 ? "power" : "powers"}`, `${r.holders.length} ${r.holders.length === 1 ? "holder" : "holders"}`],
                flag: r.sensitive.length ? { label: "Sensitive", tone: "warning" } : null,
              }))}
            />
          }
          detail={
            selected ? (
              <article aria-label="Role">
                <DetailHeader
                  title={selected.name}
                  subtitle={selected.description || undefined}
                  primary={<Button onClick={() => give(selected)}>Give to a member</Button>}
                />
                <Split label="Role">
                  <Part label="Held by" count={selected.holders.length}>
                    <DetailSection title="Held by" isEmpty={selected.holders.length === 0} empty="Nobody holds this role.">
                      <ul className="plain-list">
                        {selected.holders.map((h) => (
                          <li key={h.id} className="cluster" style={{ justifyContent: "space-between" }}>
                            <span>
                              <strong>{h.name}</strong> <span className="muted small">{h.username}</span>
                              <span className="muted small block">
                                Since {formatDate(h.since)}{h.until ? ` · until ${formatDate(h.until)}` : ""}{h.reason ? ` · ${h.reason}` : ""}
                              </span>
                            </span>
                            <Button variant="secondary" onClick={() => takeAway(selected, h)}>Take away</Button>
                          </li>
                        ))}
                      </ul>
                    </DetailSection>
                  </Part>
                  <Part label="Powers">
                    <DetailSection
                      title="Powers"
                      action={editing ? (
                        <span className="cluster">
                          <Button variant="secondary" onClick={() => setEditing(null)}>Cancel</Button>
                          <Button onClick={() => savePowers(selected, editing)} disabled={editing.length === 0}>Save powers</Button>
                        </span>
                      ) : <Button variant="secondary" onClick={() => setEditing(selected.permissions)}>Change powers</Button>}
                    >
                      {editing ? (
                        departments.map(([dept, powers]) => (
                          <fieldset key={dept} style={{ border: 0, padding: 0, margin: "0 0 10px" }}>
                            <legend className="muted small">{dept}</legend>
                            {powers.map((p) => (
                              <label key={p.code} className="block">
                                <input
                                  type="checkbox"
                                  checked={editing.includes(p.code)}
                                  onChange={(e) => setEditing(e.target.checked ? [...editing, p.code] : editing.filter((c) => c !== p.code))}
                                />{" "}
                                {p.name}{p.sensitive ? <span className="muted small"> · sensitive</span> : null}
                              </label>
                            ))}
                          </fieldset>
                        ))
                      ) : (
                        <ul className="plain-list">
                          {selected.permissions.map((code) => (
                            <li key={code}>
                              {byCode.get(code)?.name || code} <span className="muted small">{byCode.get(code)?.department}{selected.sensitive.includes(code) ? " · sensitive" : ""}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </DetailSection>
                  </Part>
                  <Part label="About this role">
                    <Facts items={[["Code", selected.code]]} />
                    {selected.holders.length === 0 ? (
                      <p><Button variant="secondary" onClick={() => remove(selected)}>Remove this role</Button></p>
                    ) : null}
                  </Part>
                </Split>
              </article>
            ) : null
          }
        />
      ) : null}
    </div>
  );
}
