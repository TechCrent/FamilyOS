"use client";

/**
 * Circle → Directory: every Family Circle account, with member
 * types, who they're connected through, and how to reach them. Console only: Circle people never see
 * each other, and family members don't browse this list.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { askForm } from "@/components/ui/ask";
import { Button } from "@/components/ui/Button";
import { flag, list, text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { LoadState } from "@/components/ui/LoadState";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { Status } from "@/components/ui/Status";
import { formatDate, formatRelative } from "@/lib/format";
import { auth, circle, circlePhotoUrl, type CirclePerson, type MemberType } from "../lib";
import { Part, Split } from "@/components/ui/Split";
import { useOpenRecord } from "@/components/ui/ListDetail";
import { useCrumb } from "@/components/ui/Crumbs";
import { CRUMB_LEVEL } from "@/lib/crumbs";

type Device = { id: string; device_label: string; platform: string; status: string; last_seen_at: string | null };

function profileFields(types: MemberType[], p?: CirclePerson): FieldSpec[] {
  return [
    ...types
      .filter((t) => !t.retired || p?.types.some((x) => x.id === t.id))
      // The first tick says the member types are required: at least one.
      .map((t, i): FieldSpec => ({ name: `type_${t.id}`, label: `${t.name}${t.retired ? " (retired)" : ""}`, type: "checkbox",
        defaultValue: Boolean(p?.types.some((x) => x.id === t.id)),
        help: [i === 0 ? "Member type (required): tick at least one." : "", t.description || ""].filter(Boolean).join(" ") || undefined })),
    { name: "connected", label: "Connected through (family members)", type: "people", valueKey: "person_id", required: true,
      defaultValue: p?.connected_through.map((c) => c.id), help: "At least one family member they're connected through." },
    { name: "phone", label: "Phone", type: "tel", defaultValue: p?.phone || "" },
    { name: "email", label: "Email", type: "email", defaultValue: p?.email || "" },
    { name: "notes", label: "Notes (only the console sees these)", type: "textarea", defaultValue: p?.notes || "" },
  ];
}

function profileBody(types: MemberType[], v: FormValues) {
  return {
    types: types.filter((t) => flag(v, `type_${t.id}`)).map((t) => t.id),
    connected_through: list(v, "connected"),
    phone: text(v, "phone"), email: text(v, "email"), notes: text(v, "notes"),
  };
}

export default function CircleDirectory() {
  const [people, setPeople] = useState<CirclePerson[] | null>(null);
  const [types, setTypes] = useState<MemberType[]>([]);
  const [q, setQ] = useState("");
  const [typeId, setTypeId] = useState("");
  const [connected, setConnected] = useState("");
  // The open person is in the address (?id=), so Back and Refresh keep to them.
  const [openId, setOpenId] = useOpenRecord("id");
  const [open, setOpen] = useState<CirclePerson | null>(null);
  useCrumb(CRUMB_LEVEL.record, open && open.account_id === openId ? open.name : null, () => setOpenId(null));
  const [devices, setDevices] = useState<Device[]>([]);
  const [photo, setPhoto] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const query = new URLSearchParams();
      if (q.trim()) query.set("q", q.trim());
      if (typeId) query.set("type", typeId);
      if (connected) query.set("connected", connected);
      const [rows, t] = await Promise.all([circle<CirclePerson[]>(`/people/${query.toString() ? `?${query}` : ""}`), circle<MemberType[]>("/types/")]);
      setPeople(rows);
      setTypes(t);
    } catch (err) {
      setError((err as Error).message);
    }
  }, [q, typeId, connected]);
  useEffect(() => {
    const t = setTimeout(() => void load(), 250);
    return () => clearTimeout(t);
  }, [load]);

  const loadPerson = useCallback(async (id: string) => {
    try {
      const p = await circle<CirclePerson>(`/people/${id}/`);
      setOpen(p);
      setPhoto((old) => {
        if (old) URL.revokeObjectURL(old);
        return null;
      });
      if (p.has_photo) setPhoto(await circlePhotoUrl(p.account_id));
      if (p.person_id) {
        const d = await auth<{ people: { devices: Device[] }[] }>(`/console/devices/?app=circle&person=${p.person_id}`);
        setDevices(d.people.flatMap((x) => x.devices));
      } else setDevices([]);
    } catch (err) {
      setError((err as Error).message);
    }
  }, []);
  useEffect(() => {
    void Promise.resolve().then(() => (openId ? loadPerson(openId) : setOpen(null)));
  }, [openId, loadPerson]);

  // "Connected through" choices: the family members anyone in the circle is connected through.
  const connections = useMemo(() => {
    const m = new Map<string, string>();
    for (const p of people || []) for (const c of p.connected_through) m.set(c.id, c.name);
    return [...m.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  }, [people]);

  function invite() {
    void askForm({
      title: "Invite someone to Family Circle",
      intro: "They get a sign-in code for Family Circle, by email too if you fill in their email. They see only what the family shares with them, and never other people in the circle.",
      submitLabel: "Create their account",
      fields: [
        { name: "legal_name", label: "Full name", type: "text", required: true },
        { name: "username", label: "Username", type: "text", required: true },
        { name: "date_of_birth", label: "Date of birth", type: "date", required: true },
        ...profileFields(types.filter((t) => !t.retired)),
      ],
      onSubmit: async (v) => {
        const made = await circle<CirclePerson & { handoff_code: string; emailed?: boolean }>("/invite/", "POST", {
          legal_name: text(v, "legal_name"), username: text(v, "username"), date_of_birth: text(v, "date_of_birth"), ...profileBody(types, v),
        });
        const sent = made.emailed ? " We emailed it to them with their username." : made.emailed === false ? " The email couldn't be sent, so give it to them yourself." : "";
        setNotice(`${made.name} is in the circle. Their sign-in code: ${made.handoff_code}.${sent}`);
        await load();
      },
    });
  }

  function edit(p: CirclePerson) {
    void askForm({
      title: `${p.name}: their place in the circle`,
      submitLabel: "Save",
      fields: profileFields(types, p),
      onSubmit: async (v) => {
        await circle(`/people/${p.account_id}/`, "PUT", profileBody(types, v));
        setNotice("Saved");
        await Promise.all([load(), loadPerson(p.account_id)]);
      },
    });
  }

  /** Add them to a family business workspace, as staff or an external professional (circle plan §4). */
  async function shareBusiness(p: CirclePerson) {
    let businesses: { id: string; name: string; modules: string[] }[] = [];
    try {
      businesses = await circle("/businesses/");
    } catch (err) {
      setError((err as Error).message);
      return;
    }
    if (!businesses.length) {
      setNotice("There are no approved family businesses to add them to.");
      return;
    }
    const modules = [...new Set(businesses.flatMap((b) => b.modules))];
    void askForm({
      title: `Add ${p.name} to a business`,
      submitLabel: "Add",
      fields: [
        { name: "business_id", label: "Business", type: "select", required: true, options: businesses.map((b) => ({ value: b.id, label: b.name })) },
        { name: "role", label: "Role", type: "select", required: true, defaultValue: "staff",
          options: [{ value: "staff", label: "Staff" }, { value: "professional", label: "External professional" }] },
        ...modules.map((m): FieldSpec => ({ name: `mod_${m}`, label: `Can see ${m}`, type: "checkbox", defaultValue: false })),
        { name: "can_edit", label: "External professional may also edit those parts", type: "checkbox", defaultValue: false },
        { name: "profession", label: "Profession (external professionals)", type: "text" },
        { name: "purpose", label: "Purpose (external professionals)", type: "text" },
        { name: "expires_on", label: "Access ends (required for external professionals)", type: "date" },
      ],
      onSubmit: async (v) => {
        await circle(`/people/${p.account_id}/share-business/`, "POST", {
          business_id: text(v, "business_id"), role: text(v, "role"), modules: modules.filter((m) => flag(v, `mod_${m}`)),
          can_edit: flag(v, "can_edit"), profession: text(v, "profession"), purpose: text(v, "purpose"), expires_on: text(v, "expires_on") || null,
        });
        setNotice("Added");
        await loadPerson(p.account_id);
      },
    });
  }

  /** Give them access to one fund: summary, linked member or view (circle plan §5). */
  async function shareFund(p: CirclePerson) {
    let funds: { id: string; name: string }[] = [];
    try {
      funds = await circle("/funds/");
    } catch (err) {
      setError((err as Error).message);
      return;
    }
    if (!funds.length) {
      setNotice("There are no active family funds to share.");
      return;
    }
    void askForm({
      title: `Give ${p.name} fund access`,
      submitLabel: "Give access",
      fields: [
        { name: "entity_id", label: "Fund", type: "select", required: true, options: funds.map((f) => ({ value: f.id, label: f.name })) },
        { name: "level", label: "Access", type: "select", required: true, defaultValue: "summary", options: [
          { value: "summary", label: "Sees the total" },
          { value: "member", label: "Linked member (can ask for money and pay dues)" },
          { value: "view", label: "Sees the records" },
        ] },
        // Sent to them with the access notice.
        { name: "reason", label: "Why", type: "text", required: true, help: "They'll see this." },
        { name: "expires_on", label: "Access ends (optional)", type: "date" },
      ],
      onSubmit: async (v) => {
        await circle(`/people/${p.account_id}/share-fund/`, "POST", {
          entity_id: text(v, "entity_id"), level: text(v, "level"), reason: text(v, "reason"), expires_on: text(v, "expires_on") || null,
        });
        setNotice("Access given");
        await loadPerson(p.account_id);
      },
    });
  }

  /** Messages, off by default; turning it on or off needs a reason and the person is told (circle plan §6a). */
  function setMessages(p: CirclePerson, enabled: boolean) {
    void askForm({
      title: enabled ? `Turn on messages for ${p.name}` : `Turn off messages for ${p.name}`,
      intro: enabled
        ? "They can message the family members they're connected through, and be added to groups family members run. Never family-wide, branch or household chats."
        : "They can no longer open or send messages. What they've already sent stays in the chats.",
      submitLabel: enabled ? "Turn on" : "Turn off",
      destructive: !enabled,
      fields: [{ name: "reason", label: "Why", type: "textarea", required: true }],
      onSubmit: async (v) => {
        await circle(`/people/${p.account_id}/messages/`, "POST", { enabled, reason: text(v, "reason") });
        setNotice(enabled ? "Messages are on" : "Messages are off");
        await loadPerson(p.account_id);
      },
    });
  }

  function takeBack(p: CirclePerson, s: NonNullable<CirclePerson["shared"]>[number]) {
    void askForm({
      title: `Take back ${s.name}`,
      intro: `${p.name} stops seeing it straight away.`,
      submitLabel: "Take it back",
      destructive: true,
      fields: [{ name: "reason", label: "Why", type: "textarea", required: true }],
      onSubmit: async (v) => {
        await circle(`/shared/${s.kind}/${s.id}/?reason=${encodeURIComponent(text(v, "reason"))}`, "DELETE");
        setNotice("Taken back");
        await loadPerson(p.account_id);
      },
    });
  }

  return (
    <div>
      <PageHeader title="Directory" intro="Everyone with a Family Circle account: relatives, in-laws, friends of the family, business partners, workers and professionals. Only the console sees this list."
        action={<NewButton onClick={invite}>Invite someone</NewButton>} />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {notice ? <Notice onDismiss={() => setNotice(null)}>{notice}</Notice> : null}
      <div className="filters cluster" role="group" aria-label="Filter the circle" style={{ marginBottom: 12 }}>
        <label className="ui-field inline"><span className="sr-only">Search</span>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name, username, phone or email" aria-label="Search the circle" />
        </label>
        <label className="ui-field inline"><span className="sr-only">Member type</span>
          <select value={typeId} onChange={(e) => setTypeId(e.target.value)} aria-label="Member type">
            <option value="">Any member type</option>
            {types.map((t) => <option key={t.id} value={t.id}>{t.name}{t.retired ? " (retired)" : ""}</option>)}
          </select>
        </label>
        <label className="ui-field inline"><span className="sr-only">Connected through</span>
          <select value={connected} onChange={(e) => setConnected(e.target.value)} aria-label="Connected through">
            <option value="">Connected through anyone</option>
            {connections.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
        </label>
      </div>

      {!people ? <LoadState label="Loading the circle" /> : !people.length ? (
        <p className="empty-line">{q || typeId || connected ? "Nobody matches." : "Nobody is in the circle yet. Invite someone to start."}</p>
      ) : (
        <div className="ui-table-wrap">
          <table className="ui-table">
            <thead><tr><th>Name</th><th>Member type</th><th>Connected through</th><th>Contact</th><th>Last signed in</th></tr></thead>
            <tbody>
              {people.map((p) => (
                <tr key={p.account_id} aria-selected={openId === p.account_id}>
                  <td>
                    <button type="button" className="link-button" onClick={() => setOpenId(p.account_id)}><strong>{p.name}</strong></button>
                    <div className="muted small">@{p.username}</div>
                    {p.needs_details ? <Status tone="warning">Needs details</Status> : null}
                  </td>
                  <td>{p.types.map((t) => t.name).join(", ") || <span className="muted">Not set</span>}</td>
                  <td>{p.connected_through.map((c) => c.name).join(", ") || <span className="muted">Not set</span>}</td>
                  <td>{[p.phone, p.email].filter(Boolean).join(" · ") || <span className="muted">None</span>}</td>
                  <td>{p.last_sign_in ? formatRelative(p.last_sign_in) : <span className="muted">Never</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {open ? (
        <section className="section-card" aria-label={`${open.name} in the circle`} style={{ marginTop: 16 }}>
          <div className="section-head">
            <div className="cluster">
              {/* A local blob URL from an authenticated fetch, so next/image can't optimise it. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {photo ? <img src={photo} alt="" width={56} height={56} style={{ borderRadius: "50%", objectFit: "cover" }} /> : null}
              <h2>{open.name}</h2>
            </div>
            <div className="cluster">
              <Button type="button" size="small" onClick={() => edit(open)}>Edit</Button>
              <Button type="button" size="small" variant="quiet" onClick={() => void shareBusiness(open)}>Add to a business</Button>
              <Button type="button" size="small" variant="quiet" onClick={() => void shareFund(open)}>Give fund access</Button>
              <Button type="button" size="small" variant="quiet" onClick={() => setMessages(open, !open.messages)}>{open.messages ? "Turn off messages" : "Turn on messages"}</Button>
              <Button type="button" size="small" variant="quiet" onClick={() => setOpenId(null)}>Close</Button>
            </div>
          </div>
          <p className="muted small">
            @{open.username}{open.invited_by ? ` · invited by ${open.invited_by}` : ""}{open.since ? ` · since ${formatDate(open.since)}` : ""}
          </p>
          <Split label="Person">
            <Part label="Shared with them" count={open.shared?.length}>
              <h3>Shared with them</h3>
              {open.shared?.length ? (
                <ul className="plain-list">
                  {open.shared.map((s) => (
                    <li key={s.id} className="cluster">
                      <span>{s.kind === "business" ? "Business" : s.kind === "fund" ? "Fund" : s.kind}: <strong>{s.name}</strong> · {s.access}{s.until ? ` until ${formatDate(s.until)}` : ""}{s.shared_by ? ` · by ${s.shared_by}` : ""}</span>
                      <Button type="button" size="small" variant="quiet" onClick={() => takeBack(open, s)}>Take back</Button>
                    </li>
                  ))}
                </ul>
              ) : <p className="muted">Nothing is shared with them yet.</p>}
            </Part>
            <Part label="Changes to details">
              <h3>Changes to their details</h3>
              {open.changes?.length ? (
                <ul className="plain-list">
                  {open.changes.map((c, i) => (
                    <li key={`${c.at}-${i}`} className="cluster">
                      <span><strong>{c.label}:</strong> {c.from || "none"} → {c.to || "none"}</span>
                      <span className="muted small">{c.by_self ? "By them" : `By ${c.by || "the console"}`}, {formatRelative(c.at)}</span>
                    </li>
                  ))}
                </ul>
              ) : <p className="muted">No changes recorded yet.</p>}
            </Part>
            <Part label="Phones" count={devices.length}>
              <h3>Their phones</h3>
              {devices.length ? (
                <ul className="plain-list">
                  {devices.map((d) => <li key={d.id}>{d.device_label || d.platform || "A phone"} · {d.status}{d.last_seen_at ? ` · last seen ${formatRelative(d.last_seen_at)}` : ""}</li>)}
                </ul>
              ) : <p className="muted">No phones yet.</p>}
            </Part>
            <Part label="About">
              <p><strong>Member type:</strong> {open.types.map((t) => t.name).join(", ") || "Not set"}</p>
              <p><strong>Connected through:</strong> {open.connected_through.map((c) => c.name).join(", ") || "Not set"}</p>
              <p><strong>Messages:</strong> {open.messages ? "On" : "Off"}</p>
              <p><strong>Contact:</strong> {[open.phone, open.email].filter(Boolean).join(" · ") || "None given"}</p>
              {open.notes ? <p><strong>Notes:</strong> {open.notes}</p> : null}
            </Part>
          </Split>
        </section>
      ) : null}
    </div>
  );
}
