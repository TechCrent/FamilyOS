"use client";

/**
 * D04 Contacts Directory (Stage 2). Who owns a contact decides what each
 * person sees; the server filters every field, and this page shows what
 * comes back.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { RecordDocuments } from "@/components/RecordDocuments";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Lock, Mail, MapPin, Phone, Siren } from "lucide-react";
import { API_BASE, apiFetch, authFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { askConfirm, askForm } from "@/components/ui/ask";
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { DetailHeader, DetailSection } from "@/components/ui/Detail";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { ListDetail } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { RecordList } from "@/components/ui/RecordList";
import { formatDate, formatDateTime, labelFor } from "@/lib/format";
import { RELATIONS } from "@/lib/choices";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { useRecordOpened } from "@/lib/navigation";
import { Part, Split } from "@/components/ui/Split";
import { addEach, usePersonNames } from "@/lib/addMany";

type Channel = { id: string; channel_type: string; value: string; label: string; is_sensitive: boolean; verification_status: string; status: string;
  source: string; recorded_by: string | null; reason: string };
type Address = { id: string; category: string; line1: string; area: string; city: string; region: string; country: string; is_sensitive: boolean;
  verification_status: string; status: string };
type Contact = {
  id: string; ownership_type: string; display_name: string; identity_type: string; organisation_name: string; title: string; occupation: string;
  categories: string[]; tags: string[]; is_emergency: boolean; emergency_kind: string; status: string; verification_status: string;
  last_verified_on: string | null; owner: string | null; is_owner: boolean; can_edit: boolean; channels: Channel[]; addresses: Address[];
  hidden_sensitive: boolean; shared_notes?: string; instructions?: string; availability?: string; private_notes?: string;
};
type Detail = Contact & {
  representatives: { id: string; name: string; role: string; starts_on: string | null; ends_on: string | null }[];
  collections: { id: string; name: string }[];
  history?: { at: string; by: string | null; action: string; detail: Record<string, unknown> }[];
  shares?: { id: string; with: string; sections: string[]; can_edit: boolean }[];
};
type Overview = {
  can: { manage: boolean; sensitive: boolean; review_identities: boolean };
  businesses: { id: string; name: string }[]; channel_types: string[]; address_types: string[]; categories: string[]; emergency_kinds: string[];
  sensitive_config: { channels: string[]; addresses: string[] };
  collections: { id: string; name: string; family: boolean; editable: boolean; contacts: { id: string; name: string }[] }[];
  maintenance: { reviews_due: { id: string; name: string }[]; missing: { id: string; name: string }[];
    proposals: { contact_id: string; name: string; channel_id: string; value: string; type: string; by: string | null; reason: string }[] };
  emergency: Contact[];
  introductions: { id: string; introducer: string; first: string; second: string; on: string | null; context: string }[];
};
type Preview = { id: string; format: string; status: string; errors: string[]; created: number;
  rows: { n: number; name: string; organisation: string; phones: string[]; emails: string[]; problems: string[]; duplicates: string[] }[] };

const ctx = () => ({ token: getToken(), familyGroupId: getFamilyGroupId() });
function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/contacts${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}
const act = <T,>(a: string, body: unknown) => call<T>(`/actions/${a}/`, "POST", body);
const msg = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");
const opts = (values: string[]) => values.map((v) => ({ value: v, label: labelFor(v) }));
const IDENTITY = ["person", "business", "government", "education", "religious", "ngo", "community", "association", "other"];
const SHARE_SECTIONS = ["channels", "addresses", "notes", "documents", "sensitive"];

async function download(path: string, name: string) {
  const { token, familyGroupId } = ctx();
  const r = await authFetch(`${API_BASE}/contacts${path}`, { headers: { "X-Family-Group-Id": familyGroupId || "" } });
  if (!r.ok) throw new Error("Export failed");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await r.blob());
  a.download = name;
  a.click();
}

function channelIcon(type: string) {
  return type === "email" ? Mail : Phone;
}

type Run = (fn: () => Promise<unknown>, done?: string, fromDialog?: boolean) => Promise<void>;

export default function ContactsPage() {
  const [ov, setOv] = useState<Overview | null>(null);
  const [rows, setRows] = useState<Contact[] | null>(null);
  const [open, setOpen] = useState<Detail | null>(null);
  const [filters, setFilters] = useState({ q: "", ownership: "", category: "", collection: "", person: "" });
  // The people filter follows the global "Viewing for" until this tab chooses differently.
  const [people, setPeople] = usePeopleFilter();
  useEffect(() => setFilters((f) => ({ ...f, person: people.join(",") })), [people]);
  const [appliedFilters, setAppliedFilters] = useState(filters);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [goTo, setGoTo] = useState<{ tab: string } | null>(null);
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const recordId = params.get("id");
  useRecordOpened("ContactRecord", recordId);

  useEffect(() => {
    const handle = window.setTimeout(() => setAppliedFilters(filters), 300);
    return () => window.clearTimeout(handle);
  }, [filters]);
  const load = useCallback(async () => {
    try {
      const query = new URLSearchParams(Object.entries(appliedFilters).filter(([, v]) => v));
      const [o, r] = await Promise.all([call<Overview>("/overview/"), call<Contact[]>(`/?${query}`)]);
      setOv(o);
      setRows(r);
    } catch (e) { setError(msg(e)); }
  }, [appliedFilters]);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  const loadDetail = useCallback(async (id: string) => {
    try { setOpen(await call<Detail>(`/${id}/`)); setError(null); } catch (e) { setError(msg(e)); }
  }, []);
  useEffect(() => {
    if (recordId) void Promise.resolve().then(() => loadDetail(recordId));
  }, [recordId, loadDetail]);

  /** From another tab: shows the contact in the list. */
  function openContact(id: string) {
    setGoTo({ tab: "All contacts" });
    setId(id);
  }

  function setId(id: string | null) {
    const query = new URLSearchParams(params.toString());
    if (id) query.set("id", id);
    else query.delete("id");
    const next = query.toString();
    const url = next ? `${pathname}?${next}` : pathname;
    if (id) router.push(url, { scroll: false });
    else router.replace(url, { scroll: false });
  }

  const run: Run = async (fn, done, fromDialog = false) => {
    setError(null);
    try {
      await fn();
    } catch (e) {
      if (fromDialog) throw e;
      setError(msg(e));
      setInfo(null);
      return;
    }
    if (done) setInfo(done);
    await load();
    if (recordId) await loadDetail(recordId);
  };

  async function upload(file: File, ownership: string) {
    const { token, familyGroupId } = ctx();
    const body = new FormData();
    body.append("file", file);
    body.append("ownership", ownership);
    const r = await authFetch(`${API_BASE}/contacts/import/`, { method: "POST", body, headers: { "X-Family-Group-Id": familyGroupId || "" } });
    const data = await r.json();
    if (!r.ok) throw new Error(data.error?.message || "Import failed");
    setPreview(data);
  }

  if (!ov) {
    return (
      <div>
        <PageHeader title="Contacts" />
        {error ? <Notice tone="error">{error}</Notice> : <LoadState label="Loading contacts" />}
      </div>
    );
  }

  const shown = recordId && open?.id === recordId ? open : null;

  const attention = ov.maintenance.proposals.length + ov.maintenance.reviews_due.length + ov.maintenance.missing.length;
  return (
    <div>
      <PageHeader
        title="Contacts"
        intro="The family's, institutions' and businesses' contacts. Personal contacts stay private unless their owner shares them or grants you read-only access; sensitive details need permission."
        action={
          <div className="cluster">
            <input ref={fileRef} aria-label="Import file" type="file" accept=".csv,.vcf,text/vcard,text/csv" hidden
              onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(f, "personal").catch((err) => setError(msg(err))); e.target.value = ""; }} />
            <NewButton onClick={() => newContact(ov, run)}>Add a contact</NewButton>
          </div>
        }
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {info ? <Notice onDismiss={() => setInfo(null)}>{info}</Notice> : null}

      <Split label="Contacts" kind="pill" param="tab" goTo={goTo}>
        <Part label="All contacts">
          <div className="filters" role="search" aria-label="Filter contacts">
            <div className="filters-people">
              <PeopleField label="People" value={people} onChange={setPeople} />
            </div>
            <input aria-label="Search contacts" placeholder="Name, number, email, town" value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} />
            <SearchSelect aria-label="Whose" value={filters.ownership} onChange={(e) => setFilters({ ...filters, ownership: e.target.value })}>
              <option value="">All contacts</option><option value="personal">Personal (with access)</option><option value="family">Family</option><option value="institutional">Institutional</option><option value="business">Business</option>
            </SearchSelect>
            <SearchSelect aria-label="Category" value={filters.category} onChange={(e) => setFilters({ ...filters, category: e.target.value })}>
              <option value="">Any category</option>
              {ov.categories.map((c) => <option key={c} value={c}>{labelFor(c)}</option>)}
            </SearchSelect>
            <SearchSelect aria-label="Collection" value={filters.collection} onChange={(e) => setFilters({ ...filters, collection: e.target.value })}>
              <option value="">Any collection</option>
              {ov.collections.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </SearchSelect>
          </div>

          {!rows ? <LoadState label="Loading contacts" /> : (
            <ListDetail
              open={Boolean(recordId)}
              onBack={() => setId(null)}
              crumb={rows.find((r) => r.id === recordId)?.display_name}
              placeholder="Choose a contact to see their details."
              list={
                <RecordList
                  label="Contacts"
                  selectedId={recordId}
                  onOpen={setId}
                  empty="No contacts."
                  items={rows.map((r) => ({
                    id: r.id,
                    title: r.display_name,
                    facts: [
                      r.organisation_name || null,
                      r.categories.length ? r.categories.map(labelFor).join(", ") : null,
                      r.ownership_type === "personal" ? (r.is_owner ? "Mine" : `Shared by ${r.owner}`) : r.owner,
                      r.channels[0]?.value,
                    ],
                    status: r.status === "inactive" ? "inactive" : null,
                    flag: r.is_emergency ? { label: "Emergency", tone: "danger" } : null,
                  }))}
                />
              }
              detail={shown ? <ContactDetail d={shown} ov={ov} run={run} /> : recordId ? <LoadState label="Loading the contact" /> : null}
            />
          )}
        </Part>
        {ov.emergency.length ? (
          <Part label="Emergency" count={ov.emergency.length}>
            <section className="emergency-strip" aria-label="Emergency contacts">
              <h2><Siren size={16} aria-hidden="true" /> Emergency</h2>
              <ul>
                {ov.emergency.map((e) => (
                  <li key={e.id}>
                    <button type="button" className="link" onClick={() => openContact(e.id)}>{e.display_name}</button>
                    <span className="muted small">{labelFor(e.emergency_kind)}</span>
                    {e.channels[0] ? <span className="num">{e.channels[0].value}</span> : null}
                  </li>
                ))}
              </ul>
            </section>
          </Part>
        ) : null}
        {attention ? (
          <Part label="Needs attention" count={attention}>
            <Maintenance ov={ov} run={run} open={openContact} />
          </Part>
        ) : null}
        <Part label="Import and export">
          <section className="card" aria-label="Import and export">
            <div className="cluster">
              <Button type="button" variant="secondary" onClick={() => fileRef.current?.click()}>Import a CSV or vCard file</Button>
              <Button type="button" variant="secondary" onClick={() => void download("/export/", "contacts.csv").catch((e) => setError(msg(e)))}>Export as CSV</Button>
              <Button type="button" variant="secondary" onClick={() => void download("/export/?as=vcf", "contacts.vcf").catch((e) => setError(msg(e)))}>Export as vCard</Button>
            </div>
            {preview ? (
              <section className="import-preview" aria-label="Import preview">
                <div className="section-head">
                  <h2>Import preview</h2>
                  <Button type="button" size="small" variant="quiet" onClick={() => setPreview(null)}>Close</Button>
                </div>
                <p>{preview.rows.length} contacts read ({preview.format}){preview.errors.length ? `, ${preview.errors.length} skipped` : ""}.</p>
                <ul className="plain-list">
                  {preview.rows.map((r) => (
                    <li key={r.n}>
                      <span>{r.name}{r.problems.length ? <span className="ui-error block">{r.problems.join(", ")}</span> : null}</span>
                      {r.duplicates.length ? <span className="muted small">May already be {r.duplicates.join(", ")}</span> : null}
                    </li>
                  ))}
                </ul>
                {preview.status === "preview" ? (
                  <Button type="button" onClick={() => void run(async () => {
                    const skip = preview.rows.filter((r) => r.duplicates.length).map((r) => r.n);
                    setPreview(await act<Preview>("import-apply", { id: preview.id, skip }));
                  }, "Imported (likely duplicates skipped).")}>Import</Button>
                ) : (
                  <div className="cluster">
                    <span>Imported {preview.created}.</span>
                    <Button type="button" variant="secondary" onClick={() => void run(async () => { await act("import-rollback", { id: preview.id }); setPreview(null); }, "Import undone.")}>Undo import</Button>
                  </div>
                )}
              </section>
            ) : null}
          </section>
        </Part>
      </Split>
    </div>
  );
}

function newContact(ov: Overview, run: Run) {
  let duplicate: { body: Record<string, unknown>; message: string } | null = null;
  const fields: FieldSpec[] = [
    {
      name: "ownership_type", label: "Whose contact", type: "select", required: true, defaultValue: "family",
      options: [
        ...(ov.can.manage ? [{ value: "family", label: "The family's" }, { value: "institutional", label: "Institutional" }] : []),
        ...(ov.businesses.length ? [{ value: "business", label: "A business's" }] : []),
      ],
    },
    { name: "business_id", label: "Business", type: "select", hidden: !ov.businesses.length, placeholder: "Only for a business contact", options: ov.businesses.map((b) => ({ value: b.id, label: b.name })) },
    { name: "identity_type", label: "Person or organisation", type: "select", required: true, defaultValue: "person", options: opts(IDENTITY) },
    { name: "display_name", label: "Name", type: "text", required: true },
    { name: "organisation_name", label: "Organisation", type: "text" },
    { name: "title", label: "Title", type: "text" },
    { name: "category", label: "Category", type: "select", options: opts(ov.categories) },
    {
      name: "phone_type", label: "Phone type", type: "select", required: true, defaultValue: "mobile",
      options: ["mobile", "personal_mobile", "landline", "whatsapp"].map((t) => ({ value: t, label: `${labelFor(t)}${ov.sensitive_config.channels.includes(t) ? " (sensitive)" : ""}` })),
    },
    { name: "phone", label: "Phone", type: "tel" },
    { name: "email", label: "Email", type: "email" },
    {
      name: "address_type", label: "Address type", type: "select", required: true, defaultValue: "office",
      options: ov.address_types.map((t) => ({ value: t, label: `${labelFor(t)}${ov.sensitive_config.addresses.includes(t) ? " (sensitive)" : ""}` })),
    },
    { name: "line1", label: "Address", type: "text" },
    { name: "city", label: "Town", type: "text" },
    { name: "shared_notes", label: "Notes everyone can see", type: "textarea", help: "Not used for a private contact." },
    { name: "private_notes", label: "Private or restricted notes", type: "textarea", help: "Only you for a private contact; sensitive for others." },
  ];
  void askForm({
    title: "Add a contact",
    submitLabel: "Add contact",
    fields,
    onSubmit: async (v: FormValues) => {
      const ownership = text(v, "ownership_type");
      if (ownership === "business" && !text(v, "business_id")) throw new Error("Choose the business this contact belongs to.");
      const channels = [];
      if (text(v, "phone")) channels.push({ channel_type: text(v, "phone_type"), value: text(v, "phone") });
      if (text(v, "email")) channels.push({ channel_type: "email", value: text(v, "email") });
      const body: Record<string, unknown> = {
        ownership_type: ownership, display_name: text(v, "display_name"), identity_type: text(v, "identity_type"),
        organisation_name: text(v, "organisation_name"), title: text(v, "title"), categories: text(v, "category") ? [text(v, "category")] : [], channels,
        shared_notes: ownership !== "personal" ? text(v, "shared_notes") : "", private_notes: text(v, "private_notes"),
        addresses: text(v, "line1") ? [{ category: text(v, "address_type"), line1: text(v, "line1"), city: text(v, "city"), country: "" }] : [],
      };
      if (ownership === "business") body.business_id = text(v, "business_id");
      try {
        await call("/", "POST", body);
      } catch (err) {
        if ((err as { code?: string }).code === "possible_duplicate") {
          duplicate = { body, message: msg(err) };
          return;
        }
        throw err;
      }
      await run(async () => undefined, "Contact added.");
    },
  }).then(async () => {
    const found = duplicate as { body: Record<string, unknown>; message: string } | null;
    if (found && (await askConfirm(found.message, { title: "Possible duplicate", confirmLabel: "Add anyway" }))) {
      await run(() => call("/", "POST", { ...found.body, confirm_duplicate: true }), "Contact added.");
    }
  });
}

function Maintenance({ ov, run, open }: { ov: Overview; run: Run; open: (id: string) => void }) {
  const m = ov.maintenance;
  if (!m.reviews_due.length && !m.missing.length && !m.proposals.length) return null;
  return (
    <section className="card" aria-label="Needs attention">
      {m.proposals.length ? (
        <>
          <h3>Suggested details</h3>
          <ul className="plain-list">
            {m.proposals.map((p) => (
              <li key={p.channel_id}>
                <span>{p.name}: {labelFor(p.type)} <strong>{p.value}</strong><span className="muted small block">From {p.by}{p.reason ? `, ${p.reason}` : ""}</span></span>
                <span className="cluster">
                  <Button type="button" size="small" variant="secondary" onClick={() => void run(() => act("channel-decide", { channel_id: p.channel_id, decision: "accept" }), "Accepted; the old detail is kept as history.")}>Accept</Button>
                  <Button type="button" size="small" variant="quiet" onClick={() => void askForm({
                    title: "Reject the suggestion", submitLabel: "Reject", destructive: true,
                    fields: [{ name: "reason", label: "Why reject it?", type: "textarea", required: true }],
                    onSubmit: (v) => run(() => act("channel-decide", { channel_id: p.channel_id, decision: "reject", reason: text(v, "reason") }), "Rejected.", true),
                  })}>Reject</Button>
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {m.reviews_due.length ? (
        <>
          <h3>Due for review</h3>
          <p className="link-row">{m.reviews_due.map((r) => <button key={r.id} type="button" className="link" onClick={() => open(r.id)}>{r.name}</button>)}</p>
        </>
      ) : null}
      {m.missing.length ? (
        <>
          <h3>No current phone or email</h3>
          <p className="link-row">{m.missing.map((r) => <button key={r.id} type="button" className="link" onClick={() => open(r.id)}>{r.name}</button>)}</p>
        </>
      ) : null}
    </section>
  );
}

function ContactDetail({ d, ov, run }: { d: Detail; ov: Overview; run: Run }) {
  const personName = usePersonNames("username");
  const editable = d.can_edit;

  function channelDecision(decision: "verify" | "outdated", c: Channel) {
    if (decision === "verify") {
      void run(() => act("channel-decide", { channel_id: c.id, decision, reason: "" }), "Updated; history kept.");
      return;
    }
    void askForm({
      title: "Mark as outdated", submitLabel: "Mark outdated",
      fields: [{ name: "reason", label: "Why?", type: "textarea", required: true }],
      onSubmit: (v) => run(() => act("channel-decide", { channel_id: c.id, decision, reason: text(v, "reason") }), "Updated; history kept.", true),
    });
  }

  function changeChannel(c: Channel) {
    void askForm({
      title: editable ? `Change ${labelFor(c.channel_type).toLowerCase()}` : `Suggest a new ${labelFor(c.channel_type).toLowerCase()}`,
      intro: editable ? "The old one is kept as history." : "A contact manager checks it first.",
      submitLabel: editable ? "Change" : "Suggest",
      fields: [
        { name: "value", label: `New ${labelFor(c.channel_type).toLowerCase()}`, type: "text", required: true },
        { name: "source", label: "Where did you get it?", type: "text" },
        { name: "reason", label: "Reason", type: "text" },
      ],
      onSubmit: (v) => run(() => act("channel", { id: d.id, channel_type: c.channel_type, value: text(v, "value"), replaces_id: c.id, source: text(v, "source"), reason: text(v, "reason") }),
        editable ? "Updated; the old one is kept as history." : "Suggested; a contact manager will check it.", true),
    });
  }

  function addChannel() {
    let held: { body: Record<string, unknown>; message: string } | null = null;
    void askForm({
      title: "Add a phone or email", submitLabel: "Add",
      fields: [
        { name: "type", label: "Type", type: "select", required: true, defaultValue: "mobile", options: opts(ov.channel_types) },
        { name: "value", label: "Number or address", type: "text", required: true },
        { name: "source", label: "Source", type: "text" },
      ],
      onSubmit: async (v) => {
        const body = { id: d.id, channel_type: text(v, "type"), value: text(v, "value"), source: text(v, "source") };
        try {
          await act("channel", body);
        } catch (err) {
          // Another contact has this number or email: ask first.
          if ((err as { code?: string }).code === "possible_duplicate") {
            held = { body, message: msg(err) };
            return;
          }
          throw err;
        }
        await run(async () => undefined, "Added.", true);
      },
    }).then(async () => {
      const found = held as { body: Record<string, unknown>; message: string } | null;
      if (found && (await askConfirm(found.message, { title: "Already on another contact", confirmLabel: "Add anyway" }))) {
        await run(() => act("channel", { ...found.body, confirm_duplicate: true }), "Added.", true);
      }
    });
  }

  /** Edit the contact's details: the server's update action, which keeps history. */
  function editDetails() {
    void askForm({
      title: "Edit details", submitLabel: "Save",
      fields: [
        { name: "organisation_name", label: "Organisation", type: "text", defaultValue: d.organisation_name },
        { name: "title", label: "Title or role", type: "text", defaultValue: d.title },
        { name: "occupation", label: "Occupation", type: "text", defaultValue: d.occupation },
        { name: "categories", label: "Categories", type: "text", defaultValue: d.categories.join(", "), help: "Separate them with commas." },
        { name: "instructions", label: "Instructions", type: "textarea", defaultValue: d.instructions || "" },
        { name: "shared_notes", label: "Notes", type: "textarea", defaultValue: d.shared_notes || "" },
        { name: "reason", label: "Why the change (optional)", type: "text" },
      ],
      onSubmit: (v) => run(() => act("update", { id: d.id, reason: text(v, "reason"), changes: {
        organisation_name: text(v, "organisation_name"), title: text(v, "title"), occupation: text(v, "occupation"),
        categories: text(v, "categories"), instructions: text(v, "instructions"), shared_notes: text(v, "shared_notes"),
      } }), "Details saved; history kept.", true),
    });
  }

  function addressDecision(decision: "verify" | "outdated", a: Address) {
    if (decision === "verify") {
      void run(() => act("address-decide", { address_id: a.id, decision, reason: "" }), "Address verified; history kept.");
      return;
    }
    void askForm({
      title: "Mark the address outdated", submitLabel: "Mark outdated",
      fields: [{ name: "reason", label: "Why?", type: "textarea", required: true }],
      onSubmit: (v) => run(() => act("address-decide", { address_id: a.id, decision, reason: text(v, "reason") }), "Address marked outdated; history kept.", true),
    });
  }

  function changeAddress(a: Address) {
    void askForm({
      title: "Change the address", submitLabel: "Save",
      intro: "The old address is kept in the history.",
      fields: [
        { name: "category", label: "Type", type: "select", required: true, defaultValue: a.category, options: opts(ov.address_types) },
        { name: "line1", label: "Address", type: "text", required: true, defaultValue: a.line1 },
        { name: "city", label: "Town", type: "text", defaultValue: a.city },
      ],
      onSubmit: (v) => run(() => act("address", { id: d.id, replaces_id: a.id, category: text(v, "category"), line1: text(v, "line1"), city: text(v, "city") }), "Address changed; history kept.", true),
    });
  }

  async function stopSharing(sh: { id: string; with: string }) {
    if (!(await askConfirm(`${sh.with} will no longer see this contact.`, { title: "Stop sharing?", confirmLabel: "Stop sharing", destructive: true }))) return;
    await run(() => act("unshare", { id: d.id, share_id: sh.id }), "Sharing stopped.");
  }

  function addAddress() {
    void askForm({
      title: "Add an address", submitLabel: "Add address",
      fields: [
        { name: "category", label: "Type", type: "select", required: true, defaultValue: "office", options: opts(ov.address_types) },
        { name: "line1", label: "Address", type: "text", required: true },
        { name: "city", label: "Town", type: "text" },
      ],
      onSubmit: (v) => run(() => act("address", { id: d.id, category: text(v, "category"), line1: text(v, "line1"), city: text(v, "city") }), "Address added.", true),
    });
  }

  function emergency() {
    void askForm({
      title: "Emergency listing", submitLabel: "Save",
      fields: [
        { name: "kind", label: "Emergency category", type: "select", placeholder: "Not an emergency contact", defaultValue: d.emergency_kind, options: opts(ov.emergency_kinds) },
        { name: "priority", label: "Priority", type: "number", min: 1, defaultValue: "1", help: "1 is called first." },
      ],
      onSubmit: (v) => {
        const kind = text(v, "kind");
        return run(() => act("emergency", { id: d.id, kind, priority: kind ? text(v, "priority") : null }), kind ? "Listed as an emergency contact." : "Removed from emergency contacts.", true);
      },
    });
  }

  function deactivate() {
    if (d.status !== "active") {
      void run(() => act("reactivate", { id: d.id }), "Reactivated.");
      return;
    }
    void askForm({
      title: "Mark inactive", intro: "Nothing is deleted.", submitLabel: "Mark inactive",
      fields: [{ name: "reason", label: "Why is it inactive?", type: "textarea", required: true }],
      onSubmit: (v) => run(() => act("deactivate", { id: d.id, reason: text(v, "reason") }), "Marked inactive; nothing deleted.", true),
    });
  }

  function share() {
    void askForm({
      title: "Share this contact", submitLabel: "Share",
      fields: [
        { name: "usernames", label: "Share with", type: "people", valueKey: "username", required: true, taken: (d.shares || []).map((s) => s.with) },
        ...SHARE_SECTIONS.map((s): FieldSpec => ({ name: `s_${s}`, label: `Share ${labelFor(s).toLowerCase()}`, type: "checkbox", defaultValue: s === "channels" })),
      ],
      onSubmit: (v) => {
        const sections = SHARE_SECTIONS.filter((s) => v[`s_${s}`] === true);
        if (!sections.length) throw new Error("Choose at least one part to share.");
        return run(() => addEach("usernames", Array.isArray(v.usernames) ? v.usernames : [], personName, (username) => act("share", { id: d.id, username, sections })), "Shared.", true);
      },
    });
  }

  function myEmergency() {
    void askForm({
      title: "Use as my emergency contact",
      intro: "Adds them to your emergency contacts in Welfare. That doesn't give them decisions or access.",
      submitLabel: "Add",
      fields: [{ name: "relationship", label: "Their relationship to you", type: "select", options: RELATIONS }],
      onSubmit: (v) => run(() => act("make-emergency-contact", { id: d.id, purpose: "primary", relationship: text(v, "relationship") }),
        "Added to your emergency contacts in Welfare. That doesn't give them decisions or access.", true),
    });
  }

  function representative() {
    void askForm({
      title: "Add a representative", submitLabel: "Add",
      fields: [{ name: "name", label: "Name", type: "text", required: true }, { name: "role", label: "Role", type: "text" }],
      onSubmit: (v) => run(() => act("representative", { id: d.id, name: text(v, "name"), role: text(v, "role") }), "Representative added.", true),
    });
  }

  function newCollection() {
    void askForm({
      title: "New collection", submitLabel: "Create",
      fields: [
        { name: "name", label: "Name", type: "text", required: true },
        { name: "family", label: "Make it a family collection", type: "checkbox", hidden: !ov.can.manage },
      ],
      onSubmit: (v) => run(() => act("collection", { name: text(v, "name"), family: ov.can.manage && v.family === true }), "Collection created.", true),
    });
  }

  function addToCollection() {
    const editableCollections = ov.collections.filter((c) => c.editable);
    void askForm({
      title: "Add to a collection", submitLabel: "Add",
      fields: [{ name: "collection_id", label: "Collection", type: "select", required: true, options: editableCollections.map((c) => ({ value: c.id, label: c.name })) }],
      onSubmit: (v) => run(() => act("collection-add", { collection_id: text(v, "collection_id"), id: d.id }), "Added to the collection.", true),
    });
  }

  const menu: MenuAction[] = [
    { label: "Edit details", onSelect: editDetails, hidden: !editable },
    { label: "Add a phone or email", onSelect: addChannel, hidden: !editable },
    { label: "Add an address", onSelect: addAddress, hidden: !editable },
    { label: "Add a representative", onSelect: representative, hidden: !(editable && d.identity_type !== "person") },
    { label: "Emergency listing", onSelect: emergency, hidden: !(editable && d.ownership_type !== "personal") },
    { label: "Use as my emergency contact", onSelect: myEmergency, hidden: !d.is_owner },
    { label: "Share", onSelect: share, hidden: !d.is_owner },
    { label: "Add to a collection", onSelect: addToCollection, hidden: !ov.collections.some((c) => c.editable) },
    { label: "New collection", onSelect: newCollection },
    { label: d.status === "active" ? "Mark inactive" : "Reactivate", onSelect: deactivate, hidden: !editable, destructive: d.status === "active" },
  ];

  return (
    <article aria-label={`Contact details ${d.display_name}`} className="contact-card">
      <DetailHeader
        title={d.display_name}
        subtitle={[d.title, d.organisation_name, d.ownership_type === "personal" ? (d.is_owner ? "Your contact" : `Shared by ${d.owner}`) : d.owner].filter(Boolean).join(" · ")}
        status={d.status !== "active" ? d.status : null}
        primary={editable ? <Button type="button" variant="secondary" onClick={() => void run(() => act("verify", { id: d.id }), "Marked verified today.")}>Mark verified</Button> : null}
        menu={<ActionMenu actions={menu} />}
      />
      <p className="muted small verified-line">
        {labelFor(d.verification_status)}{d.last_verified_on ? ` on ${formatDate(d.last_verified_on)}` : ""}
        {d.categories.length ? ` · ${d.categories.map(labelFor).join(", ")}` : ""}
        {d.is_emergency ? ` · Emergency: ${labelFor(d.emergency_kind)}` : ""}
      </p>
      {d.hidden_sensitive ? <p className="private-note"><Lock size={12} aria-hidden="true" /> Some details are restricted and not shown to you.</p> : null}

      <Split label="Contact">
        <Part label="Phone and email">
          <DetailSection title="Phone and email" isEmpty={!d.channels.length} empty="None you can see.">
            <ul className="channel-list">
              {d.channels.map((c) => {
                const Icon = channelIcon(c.channel_type);
                return (
                  <li key={c.id} aria-label={`Channel ${c.value}`} className={c.status === "outdated" ? "outdated" : undefined}>
                    <Icon size={16} aria-hidden="true" />
                    <span className="channel-main">
                      <span className="channel-value">{c.value}</span>
                      <span className="muted small">
                        {labelFor(c.channel_type)}{c.status !== "current" ? ` · ${labelFor(c.status)}` : ` · ${labelFor(c.verification_status)}`}
                        {c.is_sensitive ? " · Sensitive" : ""}{c.source ? ` · Source: ${c.source}` : ""}
                      </span>
                    </span>
                    {c.status === "current" ? (
                      <ActionMenu
                        label={`Actions for ${c.value}`}
                        actions={[
                          { label: "Verify", hidden: !editable, onSelect: () => channelDecision("verify", c) },
                          { label: editable ? "Change" : "Suggest a change", onSelect: () => changeChannel(c) },
                          { label: "Mark outdated", hidden: !editable, destructive: true, onSelect: () => channelDecision("outdated", c) },
                        ]}
                      />
                    ) : null}
                  </li>
                );
              })}
            </ul>
          </DetailSection>
        </Part>

        <Part label="Addresses">
          <DetailSection title="Addresses" isEmpty={!d.addresses.length} empty="None you can see.">
            <ul className="channel-list">
              {d.addresses.map((a) => (
                <li key={a.id}>
                  <MapPin size={16} aria-hidden="true" />
                  <span className="channel-main">
                    <span>{[a.line1, a.area, a.city, a.region, a.country].filter(Boolean).join(", ")}</span>
                    <span className="muted small">{labelFor(a.category)}{a.is_sensitive ? " · Sensitive" : ""}{a.status !== "current" ? ` · ${labelFor(a.status)}` : ` · ${labelFor(a.verification_status)}`}</span>
                  </span>
                  {a.status === "current" && editable ? (
                    <ActionMenu
                      label={`Actions for ${a.line1}`}
                      actions={[
                        { label: "Verify", onSelect: () => addressDecision("verify", a), hidden: a.verification_status === "verified" },
                        { label: "Change", onSelect: () => changeAddress(a) },
                        { label: "Mark outdated", destructive: true, onSelect: () => addressDecision("outdated", a) },
                      ]}
                    />
                  ) : null}
                </li>
              ))}
            </ul>
          </DetailSection>
        </Part>

        {d.shared_notes || d.instructions || d.private_notes ? (
          <Part label="Notes">
            <DetailSection title="Notes">
              {d.instructions ? <p className="prose"><strong>Instructions</strong> {d.instructions}</p> : null}
              {d.shared_notes ? <p className="prose">{d.shared_notes}</p> : null}
              {d.private_notes ? <p className="private-note"><Lock size={12} aria-hidden="true" /> <span>{d.private_notes}</span></p> : null}
            </DetailSection>
          </Part>
        ) : null}

        {d.representatives.length || d.shares?.length ? <Part label="People">
          {d.representatives.length ? (
            <DetailSection title="Representatives">
              <ul className="plain-list">
                {d.representatives.map((r) => (
                  <li key={r.id}>
                    <span>{r.name}{r.role ? <span className="muted small"> · {r.role}</span> : null}</span>
                    <span className="muted small">{r.starts_on ? formatDate(r.starts_on) : "Start unknown"} to {r.ends_on ? formatDate(r.ends_on) : "now"}</span>
                  </li>
                ))}
              </ul>
            </DetailSection>
          ) : null}

          {d.shares?.length ? (
            <DetailSection title="Shared with">
              <ul className="plain-list">
                {d.shares.map((s) => (
                  <li key={s.id}>
                    <span>{s.with}<span className="muted small"> · {s.sections.map(labelFor).join(", ")}</span></span>
                    <Button type="button" size="small" variant="quiet" onClick={() => void stopSharing(s)}>Stop sharing</Button>
                  </li>
                ))}
              </ul>
            </DetailSection>
          ) : null}
        </Part> : null}

        {d.history ? (
          <Part label="History">
            <DetailSection title="History" isEmpty={!d.history.length}>
              <ol className="timeline">
                {d.history.map((h, n) => (
                  <li key={n} className="timeline-item">
                    <span className="timeline-body">
                      <span className="timeline-title">{labelFor(h.action)}</span>
                      <span className="timeline-meta">{formatDateTime(h.at)} · {h.by}</span>
                    </span>
                  </li>
                ))}
              </ol>
            </DetailSection>
          </Part>
        ) : null}
        {/* Documents on this record; hidden when not allowed. */}
        <Part label="Documents">
          <RecordDocuments recordType="ContactRecord" recordId={d.id} />
        </Part>
      </Split>
    </article>
  );
}
