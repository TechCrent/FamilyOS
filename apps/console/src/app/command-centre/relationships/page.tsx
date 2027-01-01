"use client";

/**
 * D03 Relationships and Social Connections (Stage 2). Ownership decides who
 * sees what; the server applies it and this page shows what comes back.
 */
import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Download, Lock } from "lucide-react";
import { API_BASE, apiFetch, authFetch } from "@/lib/api";
import { getFamilyGroupId, getToken } from "@/lib/session";
import { askConfirm, askForm } from "@/components/ui/ask";
import { ActionMenu, type MenuAction } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { DetailHeader, DetailSection, Facts } from "@/components/ui/Detail";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { ListDetail } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { PersonPicker } from "@/components/ui/PersonPicker";
import { RecordList } from "@/components/ui/RecordList";
import { SectionNav } from "@/components/ui/SectionNav";
import { Status } from "@/components/ui/Status";
import { formatDate, formatDateTime, formatDue, labelFor, statusTone } from "@/lib/format";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { Part, Split } from "@/components/ui/Split";
import { addEach, usePersonNames } from "@/lib/addMany";

type Rel = {
  id: string; scope: string; counterpart_name: string; counterpart_kind: string; relationship_category: string; description: string;
  status: string; importance: string; verification_status: string; location: string; start_date: string | null; end_date: string | null;
  owner: string | null; is_owner: boolean; can_edit: boolean; representing: boolean; visibility: string; responsible: string | null;
};
type Interaction = { id: string; title: string; kind: string; occurred_on: string | null; summary: string; outcome: string; follow_up: string;
  private_note: string | null; recorded_by: string; corrected: boolean; with?: string };
type Reminder = { id: string; title: string; kind: string; due_on: string; repeat: string; overdue: boolean; completed: boolean; with: string };
type Handover = { id: string; with: string; recipient: string; parts: string[]; condition: string; status: string; released?: Record<string, unknown> };
type Detail = Rel & {
  origin: string; source: string; private_notes?: string; associated_people: { id: string; name: string }[];
  representatives: { id: string; name: string; role: string; starts_on: string | null; ends_on: string | null }[];
  history: { at: string; by: string | null; action: string; changes: Record<string, unknown>; on_behalf_of: string | null }[];
  reminders: Reminder[]; interactions: Interaction[];
  shares?: { id: string; with: string; include_interactions: boolean; expires_on: string | null }[];
  handovers?: Handover[];
};
type Resp = { id: string; reference: string; category: string; custom_label: string; scope: string; responsible: string; related: string;
  status: string; expires_on: string | null; review_on: string | null; expiring: boolean; actions: string[]; accepted: boolean;
  requires_acceptance: boolean; may_delegate: boolean; history: { at: string; by: string; action: string; note: string }[];
  incidents: { by: string | null; description: string }[] };
type Sens = { id: string; subject: string; category: string; status: string; classification: string; mine: boolean };
type SensDetail = Sens & { description: string; history: { at: string; by: string; action: string; note: string }[]; actions: string[];
  access: { id: string; username: string; can_review: boolean }[] | null; access_log: { at: string; by: string | null; action: string }[] | null; note: string };
type Overview = {
  can: { manage_family: boolean; authorise: boolean; release: boolean };
  businesses: { id: string; name: string }[]; represented: { id: string; name: string }[];
  categories: Record<string, string[]>; institution_types: string[]; interaction_kinds: string[]; reminder_kinds: string[];
  responsibility_categories: string[]; sensitive_categories: string[]; classifications: string[]; handover_parts: string[];
  reminders: Reminder[];
};
type Net = { nodes: { id: string; name: string; type: string }[]; links: { id: string; from: string; to: string; category: string; status: string;
  verification: string; historical: boolean }[]; mutual: { node: string; connected_through: string[] }[]; note: string };

const ctx = () => ({ token: getToken(), familyGroupId: getFamilyGroupId() });
function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/social${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}
const act = <T,>(a: string, body: unknown) => call<T>(`/actions/${a}/`, "POST", body);
const msg = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");
const opts = (values: string[]) => values.map((v) => ({ value: v, label: labelFor(v) }));

const SECTIONS = [
  { id: "family", label: "Family and institutions" },
  { id: "people", label: "Personal (with access)" },
  { id: "business", label: "Business" },
  { id: "responsibilities", label: "Responsibilities" },
  { id: "restricted", label: "Restricted records" },
  { id: "handover", label: "Handover" },
  { id: "map", label: "Map" },
] as const;
type Tab = (typeof SECTIONS)[number]["id"];

type Run = (fn: () => Promise<unknown>, done?: string, fromDialog?: boolean) => Promise<void>;

/** One reason, asked in a dialog. */
function withNote(run: Run, title: string, label: string, submit: string, fn: (note: string) => Promise<unknown>, done: string, destructive = false) {
  void askForm({
    title, submitLabel: submit, destructive,
    fields: [{ name: "note", label, type: "textarea", required: true }],
    onSubmit: (v) => run(() => fn(text(v, "note")), done, true),
  });
}

export default function RelationshipsPage() {
  const [ov, setOv] = useState<Overview | null>(null);
  const [rows, setRows] = useState<Rel[] | null>(null);
  const [open, setOpen] = useState<Detail | null>(null);
  const [q, setQ] = useState("");
  const [appliedQ, setAppliedQ] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const recordId = params.get("id");
  const requested = params.get("section");
  const tab: Tab = SECTIONS.some((s) => s.id === requested) ? (requested as Tab) : "family";
  // The administrator view: filter by people.
  const [people, setPeople] = usePeopleFilter();
  const scope = tab === "people" ? "personal" : tab === "family" ? "" : tab === "business" ? "business" : null;

  useEffect(() => {
    const handle = window.setTimeout(() => setAppliedQ(q), 300);
    return () => window.clearTimeout(handle);
  }, [q]);

  const load = useCallback(async () => {
    try {
      setOv(await call<Overview>("/overview/"));
      if (scope !== null) {
        const query = new URLSearchParams();
        if (scope) query.set("scope", scope);
        if (appliedQ) query.set("q", appliedQ);
        if (people.length) query.set("person", people.join(","));
        let found = await call<Rel[]>(`/relationships/?${query}`);
        if (tab === "family") found = found.filter((r) => r.scope === "family" || r.scope === "institutional");
        setRows(found);
      }
    } catch (e) { setError(msg(e)); }
  }, [scope, appliedQ, tab, people]);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);

  const loadDetail = useCallback(async (id: string) => {
    try { setOpen(await call<Detail>(`/relationships/${id}/`)); } catch (e) { setError(msg(e)); }
  }, []);
  useEffect(() => {
    if (recordId && scope !== null) void Promise.resolve().then(() => loadDetail(recordId));
  }, [recordId, scope, loadDetail]);

  function setQuery(change: (q: URLSearchParams) => void, push = false) {
    const query = new URLSearchParams(params.toString());
    change(query);
    const next = query.toString();
    const url = next ? `${pathname}?${next}` : pathname;
    if (push) router.push(url, { scroll: false });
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
    if (recordId && scope !== null) await loadDetail(recordId);
  };

  if (!ov) {
    return (
      <div>
        <PageHeader title="Relationships" />
        {error ? <Notice tone="error">{error}</Notice> : <LoadState label="Loading relationships" />}
      </div>
    );
  }

  const canCreate = tab === "people" || (tab === "family" && ov.can.manage_family) || (tab === "business" && ov.businesses.length > 0);
  const shown = recordId && open?.id === recordId ? open : null;

  return (
    <div>
      <PageHeader
        title="Relationships"
        intro="The family's relationships with other families, institutions and businesses. Personal relationships stay private unless their owner shares them or grants you read-only access."
        action={
          <div className="cluster">
            <ActionMenu label="Export" icon={<Download size={16} aria-hidden="true" />} actions={[{ label: "Export relationships (CSV)", onSelect: () => void exportCsv().catch((e) => setError(msg(e))) }]} />
            {scope !== null && canCreate ? <NewButton onClick={() => newRelationship(ov, tab, run)}>Record a relationship</NewButton> : null}
          </div>
        }
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {info ? <Notice onDismiss={() => setInfo(null)}>{info}</Notice> : null}

      {ov.reminders.length ? (
        <section className="reminder-strip" aria-label="Reminders">
          <h2 className="reminder-strip-title">Coming up</h2>
          <ul>
            {ov.reminders.map((r) => (
              <li key={r.id}>
                <span>
                  <strong>{r.title}</strong>
                  <span className={r.overdue ? "reminder-due overdue" : "reminder-due"}>{formatDue(r.due_on)} · {r.with}</span>
                </span>
                <Button type="button" size="small" variant="quiet" onClick={() => void run(() => act("reminder-done", { id: r.id }), "Done.")}>Done</Button>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <SectionNav crumb={1} label="Relationship sections" sections={[...SECTIONS]} value={tab} onChange={(id) => setQuery((query) => { query.set("section", id); query.delete("id"); })} />

      {scope !== null ? (
        <>
          <div className="filters">
            <div className="filters-people">
              <PeopleField label="People" includeDeceased value={people} onChange={setPeople} />
            </div>
            <input aria-label="Search relationships" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} />
            {!canCreate ? (
              <span className="muted small">
                {tab === "family" ? "Family and institutional relationships are kept by relationship managers." : "You don't manage any business workspaces."}
              </span>
            ) : null}
          </div>
          {!rows ? <LoadState label="Loading" /> : (
            <ListDetail
              crumbLevel={2}
              open={Boolean(recordId)}
              onBack={() => setQuery((query) => query.delete("id"))}
              crumb={rows.find((r) => r.id === recordId)?.counterpart_name}
              placeholder="Choose a relationship to see its interactions and history."
              list={
                <RecordList
                  label="Relationships"
                  selectedId={recordId}
                  onOpen={(id) => setQuery((query) => query.set("id", id), true)}
                  empty="Nothing here yet."
                  items={rows.map((r) => ({
                    id: r.id,
                    title: r.counterpart_name,
                    facts: [
                      labelFor(r.relationship_category),
                      r.scope !== "personal" ? r.owner : r.representing ? `For ${r.owner}` : r.is_owner ? null : `Shared by ${r.owner}`,
                      r.location || null,
                    ],
                    status: r.status !== "active" ? r.status : null,
                    flag: r.importance === "high" ? { label: "Important", tone: "info" } : null,
                  }))}
                />
              }
              detail={shown ? <RelDetail d={shown} ov={ov} run={run} /> : recordId ? <LoadState label="Loading" /> : null}
            />
          )}
        </>
      ) : null}
      {tab === "responsibilities" ? <Responsibilities ov={ov} run={run} /> : null}
      {tab === "restricted" ? <Restricted ov={ov} run={run} /> : null}
      {tab === "handover" ? <HandoverTab run={run} /> : null}
      {tab === "map" ? <MapTab ov={ov} /> : null}
    </div>
  );
}

async function exportCsv() {
  const { token, familyGroupId } = ctx();
  const r = await authFetch(`${API_BASE}/social/export/`, { headers: { "X-Family-Group-Id": familyGroupId || "" } });
  if (!r.ok) throw new Error("Export failed");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await r.blob());
  a.download = "relationships.csv";
  a.click();
}

function newRelationship(ov: Overview, tab: Tab, run: Run) {
  const cats = tab === "people" ? ov.categories.personal : tab === "business" ? ov.categories.business : ov.categories.family;
  let duplicate: { body: Record<string, unknown>; message: string } | null = null;
  const fields: FieldSpec[] = [
    { name: "on_behalf_of", label: "For", type: "select", placeholder: "For me", hidden: !(tab === "people" && ov.represented.length), options: ov.represented.map((p) => ({ value: p.id, label: `For ${p.name}` })) },
    { name: "business_id", label: "Business", type: "select", required: tab === "business", hidden: tab !== "business", options: ov.businesses.map((b) => ({ value: b.id, label: b.name })) },
    {
      name: "counterpart_kind", label: "With", type: "select", hidden: tab !== "family", defaultValue: "family",
      options: [{ value: "family", label: "Another family" }, { value: "person", label: "A person" }, { value: "institution", label: "An institution" }],
    },
    { name: "institution_type", label: "Type of institution", type: "select", hidden: tab !== "family", placeholder: "Only for an institution", options: opts(ov.institution_types) },
    { name: "counterpart_name", label: "Name", type: "text", required: true },
    { name: "relationship_category", label: "Category", type: "text", required: true, suggestions: opts(cats), help: "Choose a suggestion or type your own." },
    { name: "origin", label: "How it began", type: "text" },
    { name: "start_date", label: "Since", type: "date" },
    { name: "importance", label: "Importance", type: "select", required: true, defaultValue: "normal", options: opts(["low", "normal", "high"]) },
    { name: "location", label: "Location", type: "text" },
    { name: "description", label: "Description", type: "textarea" },
    { name: "private_notes", label: "Private notes", type: "textarea", hidden: tab !== "people", help: "Only you ever see these. Not saved when recording for someone else." },
    {
      name: "visibility", label: "Who can see it", type: "select", hidden: tab !== "family", defaultValue: "family",
      options: [{ value: "family", label: "All family members" }, { value: "managers", label: "Relationship managers and people involved" }],
    },
  ];
  void askForm({
    title: "Record a relationship",
    submitLabel: "Record",
    fields,
    onSubmit: async (v: FormValues) => {
      const kind = tab === "people" ? "person" : tab === "business" ? "organisation" : text(v, "counterpart_kind") || "family";
      const body: Record<string, unknown> = {
        counterpart_name: text(v, "counterpart_name"), relationship_category: text(v, "relationship_category"), counterpart_kind: kind,
        scope: tab === "people" ? "personal" : tab === "business" ? "business" : kind === "institution" ? "institutional" : "family",
        description: text(v, "description"), origin: text(v, "origin"), start_date: text(v, "start_date"), location: text(v, "location"),
        importance: text(v, "importance"), business_id: text(v, "business_id"), institution_type: text(v, "institution_type"),
        visibility: tab === "family" ? text(v, "visibility") : "family", on_behalf_of: text(v, "on_behalf_of"),
        private_notes: tab === "people" && !text(v, "on_behalf_of") ? text(v, "private_notes") : "",
      };
      for (const k of Object.keys(body)) if (body[k] === "") delete body[k];
      try {
        await call("/relationships/", "POST", body);
      } catch (err) {
        if ((err as { code?: string }).code === "possible_duplicate") {
          duplicate = { body, message: msg(err) };
          return;
        }
        throw err;
      }
      await run(async () => undefined, "Recorded.");
    },
  }).then(async () => {
    const found = duplicate as { body: Record<string, unknown>; message: string } | null;
    if (found && (await askConfirm(found.message, { title: "Possible duplicate", confirmLabel: "Record anyway" }))) {
      await run(() => call("/relationships/", "POST", { ...found.body, confirm_duplicate: true }), "Recorded.");
    }
  });
}

function RelDetail({ d, ov, run }: { d: Detail; ov: Overview; run: Run }) {
  const personName = usePersonNames("username");
  // Name, category, importance and description can be corrected.
  function editDetails() {
    const cats = [...ov.categories.personal, ...ov.categories.business, ...ov.categories.family];
    void askForm({
      title: `Edit ${d.counterpart_name}`,
      submitLabel: "Save",
      fields: [
        { name: "counterpart_name", label: "Name", type: "text", required: true, defaultValue: d.counterpart_name },
        { name: "relationship_category", label: "Category", type: "text", required: true, defaultValue: d.relationship_category,
          suggestions: opts([...new Set(cats)]), help: "Choose a suggestion or type your own." },
        { name: "importance", label: "Importance", type: "select", required: true, defaultValue: d.importance || "normal", options: opts(["low", "normal", "high"]) },
        { name: "description", label: "Description", type: "textarea", defaultValue: d.description },
      ],
      onSubmit: (v) => run(() => act("update", { id: d.id, changes: {
        counterpart_name: text(v, "counterpart_name"), relationship_category: text(v, "relationship_category"),
        importance: text(v, "importance"), description: text(v, "description"),
      } }), "Saved.", true),
    });
  }
  function reminder() {
    void askForm({
      title: "Set a reminder",
      submitLabel: "Set reminder",
      fields: [
        { name: "title", label: "Reminder", type: "text", required: true },
        { name: "due_on", label: "Due", type: "date", required: true },
        { name: "repeat", label: "Repeat", type: "select", required: true, defaultValue: "none", options: opts(["none", "weekly", "monthly", "yearly"]) },
      ],
      onSubmit: (v) => run(() => act("reminder", { id: d.id, title: text(v, "title"), due_on: text(v, "due_on"), repeat: text(v, "repeat") }), "Reminder set.", true),
    });
  }
  function representative() {
    void askForm({
      title: "Add a representative",
      submitLabel: "Add",
      fields: [
        { name: "name", label: "Representative's name", type: "text", required: true },
        { name: "role", label: "Their role", type: "text" },
      ],
      onSubmit: (v) => run(() => act("representative", { id: d.id, name: text(v, "name"), role: text(v, "role") }), "Representative added.", true),
    });
  }
  function share() {
    void askForm({
      title: "Share this relationship",
      intro: "Private notes are never shared.",
      submitLabel: "Share",
      fields: [
        { name: "usernames", label: "Share with", type: "people", valueKey: "username", required: true, taken: (d.shares || []).map((s) => s.with) },
        { name: "include_interactions", label: "Include the interaction summaries", type: "checkbox" },
      ],
      onSubmit: (v) => run(() => addEach("usernames", Array.isArray(v.usernames) ? v.usernames : [], personName, (username) => act("share", { id: d.id, username, include_interactions: v.include_interactions === true })), "Shared.", true),
    });
  }
  function handover() {
    void askForm({
      title: "Designate for handover",
      intro: "Only the parts you choose are released, and only when the condition is met.",
      submitLabel: "Designate",
      fields: [
        { name: "recipient", label: "Who should receive it", type: "person", valueKey: "username", required: true },
        ...ov.handover_parts.map((p): FieldSpec => ({ name: `part_${p}`, label: `Release ${labelFor(p).toLowerCase()}`, type: "checkbox", defaultValue: ["basic", "context", "interactions", "follow_ups"].includes(p) })),
        { name: "condition", label: "Release on", type: "select", required: true, defaultValue: "death", options: opts(["death", "incapacity", "other"]) },
        { name: "condition_detail", label: "Describe the condition", type: "text", help: "Only when the condition is Other." },
        { name: "instructions", label: "Instructions for them", type: "textarea" },
      ],
      onSubmit: (v) => {
        const parts = ov.handover_parts.filter((p) => v[`part_${p}`] === true);
        if (!parts.length) throw new Error("Choose at least one part to release.");
        const condition = text(v, "condition");
        return run(() => act("handover", {
          id: d.id, recipient: text(v, "recipient"), parts, condition, instructions: text(v, "instructions"),
          condition_detail: condition === "other" ? text(v, "condition_detail") : "",
        }), "Designated for handover.", true);
      },
    });
  }
  function logInteraction() {
    void askForm({
      title: `Log an interaction with ${d.counterpart_name}`,
      submitLabel: "Log interaction",
      fields: [
        { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "call", options: opts(ov.interaction_kinds) },
        { name: "title", label: "Title", type: "text" },
        { name: "summary", label: "Summary", type: "textarea", required: true, help: "Follows the relationship's sharing." },
        { name: "follow_up", label: "Follow-up needed", type: "text" },
        { name: "create_task", label: "Make the follow-up a task", type: "checkbox" },
        { name: "private_note", label: "Private note", type: "textarea", help: "Only you." },
      ],
      onSubmit: (v) =>
        run(() => call(`/relationships/${d.id}/interactions/`, "POST", {
          kind: text(v, "kind"), title: text(v, "title"), summary: text(v, "summary"), outcome: "", follow_up: text(v, "follow_up"),
          private_note: text(v, "private_note"), create_task: v.create_task === true,
        }), "Logged.", true),
    });
  }

  const statusMoves: MenuAction[] = d.can_edit
    ? ["active", "inactive", "former"].filter((s) => s !== d.status).map((s) => ({
        label: s === "active" ? "Re-establish" : `Mark ${s}`,
        onSelect: () => void run(() => act("update", { id: d.id, changes: { status: s } }), s === "active" ? "Re-established; earlier history kept." : `Marked ${s}.`),
      }))
    : [];

  return (
    <article aria-label={`Details of ${d.counterpart_name}`}>
      <DetailHeader
        title={d.counterpart_name}
        subtitle={[labelFor(d.relationship_category), d.owner, d.start_date ? `Since ${formatDate(d.start_date)}` : null].filter(Boolean).join(" · ")}
        status={d.status}
        primary={d.can_edit ? <Button type="button" onClick={logInteraction}>Log an interaction</Button> : null}
        menu={
          <ActionMenu
            actions={[
              { label: "Edit details", onSelect: editDetails, hidden: !d.can_edit },
              { label: "Set a reminder", onSelect: reminder, hidden: !d.can_edit },
              { label: "Add a representative", onSelect: representative, hidden: !d.can_edit || d.scope === "personal" },
              { label: "Share", onSelect: share, hidden: !d.is_owner },
              { label: "Designate for handover", onSelect: handover, hidden: !d.is_owner },
              ...statusMoves,
            ]}
          />
        }
      />
      <Split label="Relationship">
        <Part label="Details">
          {d.description ? <p className="prose rel-desc">{d.description}</p> : null}
          <Facts
            items={[
              ["How it began", d.origin],
              ["Verification", labelFor(d.verification_status)],
              ["Until", d.end_date ? formatDate(d.end_date) : null],
              ["Location", d.location],
              ["Scope", labelFor(d.scope)],
            ]}
          />
          {d.private_notes !== undefined ? (
            <p aria-label="Private notes" className="private-note"><Lock size={12} aria-hidden="true" /> <span><strong>Private notes</strong> {d.private_notes || "None"}</span></p>
          ) : null}
        </Part>

        <Part label="Interactions">
          <DetailSection title="Interactions" isEmpty={!d.interactions.length} empty="None logged. That says nothing about the relationship.">
            <ol className="history compact">
              {d.interactions.map((x) => (
                <li key={x.id} className="history-item">
                  <span className="history-date">{x.occurred_on ? formatDate(x.occurred_on) : "Undated"}</span>
                  <div className="history-body">
                    <p className="history-title">{labelFor(x.kind)}{x.title ? `: ${x.title}` : ""}</p>
                    <p className="thread-body">{x.summary}</p>
                    {x.outcome ? <p className="muted small">Outcome: {x.outcome}</p> : null}
                    {x.follow_up ? <p className="muted small">Follow-up: {x.follow_up}</p> : null}
                    {x.private_note ? <p className="private-note small"><Lock size={11} aria-hidden="true" /> {x.private_note}</p> : null}
                    <p className="muted small">By {x.recorded_by}{x.corrected ? " · corrected" : ""}</p>
                  </div>
                </li>
              ))}
            </ol>
          </DetailSection>
        </Part>

        {d.reminders.length ? (
          <Part label="Reminders" count={d.reminders.length}>
            <DetailSection title="Reminders">
              <ul className="plain-list">
                {d.reminders.map((r) => (
                  <li key={r.id}>
                    <span>{r.title}</span>
                    <span className="muted small">{formatDate(r.due_on)}{r.repeat !== "none" ? ` · ${labelFor(r.repeat)}` : ""}{r.completed ? " · Done" : ""}</span>
                  </li>
                ))}
              </ul>
            </DetailSection>
          </Part>
        ) : null}

        {d.representatives.length ? (
          <Part label="Representatives">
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
          </Part>
        ) : null}

        {d.is_owner ? (
          <Part label="Sharing">
            <DetailSection title="Shared with" isEmpty={!(d.shares || []).length} empty="Nobody. It's private." action={<Button type="button" size="small" variant="quiet" onClick={share}>Share</Button>}>
              <ul className="plain-list">
                {(d.shares || []).map((s) => (
                  <li key={s.id}>
                    <span>{s.with}{s.include_interactions ? <span className="muted small"> · with interactions</span> : null}</span>
                    <Button type="button" size="small" variant="quiet" onClick={() => void run(() => act("unshare", { id: d.id, share_id: s.id }), "Sharing stopped.")}>Stop sharing</Button>
                  </li>
                ))}
              </ul>
              {(d.handovers || []).map((h) => (
                <p key={h.id} className="muted small">Handover to {h.recipient} on {h.condition}: {h.parts.map(labelFor).join(", ")} · {labelFor(h.status)}</p>
              ))}
            </DetailSection>
          </Part>
        ) : null}

        <Part label="History">
          <DetailSection title="History">
            <ol className="timeline">
              {d.history.map((h, n) => (
                <li key={n} className="timeline-item">
                  <span className="timeline-body">
                    <span className="timeline-title">{labelFor(h.action)}</span>
                    <span className="timeline-meta">{formatDateTime(h.at)} · {h.by}{h.on_behalf_of ? ` for ${h.on_behalf_of}` : ""}</span>
                  </span>
                </li>
              ))}
            </ol>
          </DetailSection>
        </Part>
      </Split>
    </article>
  );
}

function Responsibilities({ ov, run }: { ov: Overview; run: Run }) {
  const [rows, setRows] = useState<Resp[] | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const load = useCallback(() => call<Resp[]>("/responsibilities/").then(setRows).catch(() => setRows([])), []);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);
  const go = (r: Resp, a: string, extra: Record<string, unknown> = {}, done = "Updated.", fromDialog = false) =>
    run(async () => { await act(`responsibility-${a}`, { id: r.id, ...extra }); await load(); }, done, fromDialog);

  function entrust() {
    void askForm({
      title: "Entrust a responsibility",
      intro: "An internal record of a duty with a defined scope. It is not legal authority.",
      submitLabel: "Propose",
      fields: [
        { name: "category", label: "Kind", type: "select", required: true, defaultValue: "key_custody", options: opts(ov.responsibility_categories) },
        { name: "custom_label", label: "Name", type: "text", help: "Only for Other." },
        { name: "scope", label: "Exactly what they're trusted with", type: "textarea", required: true },
        { name: "responsible_username", label: "Family member", type: "person", valueKey: "username" },
        { name: "responsible_name", label: "Or an outside person or organisation", type: "text" },
        { name: "related_label", label: "Related property, business or event", type: "text" },
        { name: "expires_on", label: "Expires on", type: "date" },
        { name: "personal", label: "About my own affairs (I authorise it)", type: "checkbox" },
        { name: "may_delegate", label: "They may delegate it", type: "checkbox" },
      ],
      onSubmit: (v) =>
        run(async () => {
          await act("responsibility", {
            category: text(v, "category"), custom_label: text(v, "custom_label"), scope: text(v, "scope"),
            responsible_username: text(v, "responsible_username"), responsible_name: text(v, "responsible_name"), related_label: text(v, "related_label"),
            expires_on: text(v, "expires_on") || undefined, personal: v.personal === true, may_delegate: v.may_delegate === true,
          });
          await load();
        }, v.personal === true ? "Proposed; authorise it to send it." : "Proposed for authorisation.", true),
    });
  }

  const open = rows?.find((r) => r.id === openId) || null;
  const menu = (r: Resp): MenuAction[] => [
    { label: "Authorise", hidden: !(r.actions.includes("authorise") && r.status === "proposed"), onSelect: () => void go(r, "authorise", {}, "Authorised.") },
    { label: "Accept", hidden: !(r.actions.includes("responsible") && r.status === "authorised"), onSelect: () => void go(r, "accept", {}, "Accepted.") },
    { label: "Decline", hidden: !(r.actions.includes("responsible") && r.status === "authorised"), onSelect: () => withNote(run, "Decline", "Why decline?", "Decline", (note) => act("responsibility-decline", { id: r.id, note }).then(load), "Declined.") },
    { label: "Complete", hidden: !((r.actions.includes("responsible") || r.actions.includes("authorise")) && r.status === "active"), onSelect: () => withNote(run, "Complete", "Completion notes", "Complete", (note) => act("responsibility-complete", { id: r.id, note }).then(load), "Completed.") },
    { label: "Report an incident", hidden: r.status !== "active", onSelect: () => withNote(run, "Report an incident", "What happened?", "Report", (description) => act("responsibility-incident", { id: r.id, description }).then(load), "Incident reported.") },
    {
      label: "Delegate", hidden: !(r.actions.includes("responsible") && r.may_delegate && r.status === "active"),
      onSelect: () => void askForm({
        title: "Delegate", submitLabel: "Propose delegation",
        fields: [
          { name: "username", label: "Delegate to", type: "person", valueKey: "username", required: true },
          { name: "scope", label: "Exactly what you are delegating", type: "textarea", required: true },
        ],
        onSubmit: (v) => go(r, "delegate", { responsible_username: text(v, "username"), scope: text(v, "scope") }, "Delegation proposed.", true),
      }),
    },
    {
      label: "Renew", hidden: !(r.actions.includes("authorise") && ["active", "under_review", "expired"].includes(r.status)),
      onSelect: () => void askForm({
        title: "Renew", submitLabel: "Renew",
        fields: [{ name: "expires_on", label: "New expiry", type: "date", required: true }],
        onSubmit: (v) => go(r, "renew", { expires_on: text(v, "expires_on") }, "Renewed.", true),
      }),
    },
    { label: "Revoke", destructive: true, hidden: !(r.actions.includes("authorise") && ["active", "authorised", "under_review", "proposed"].includes(r.status)), onSelect: () => withNote(run, "Revoke", "Reason for revoking", "Revoke", (note) => act("responsibility-revoke", { id: r.id, note }).then(load), "Revoked.", true) },
  ];

  return (
    <section aria-label="Responsibilities">
      <div className="section-head">
        <p className="muted small">Specific duties with a defined scope. They are internal records, not legal authority, and not a measure of trust.</p>
        <NewButton onClick={entrust}>Entrust a responsibility</NewButton>
      </div>
      {!rows ? <LoadState label="Loading" /> : (
        <ListDetail
          crumbLevel={2}
          open={Boolean(open)}
          onBack={() => setOpenId(null)}
          crumb={open ? labelFor(open.custom_label || open.category) : null}
          placeholder="Choose a responsibility to see its scope and history."
          list={
            <RecordList
              label="Responsibilities"
              selectedId={openId}
              onOpen={setOpenId}
              empty="None."
              items={rows.map((r) => ({
                id: r.id,
                title: labelFor(r.custom_label || r.category),
                facts: [r.reference, r.responsible, r.expires_on ? `Until ${formatDate(r.expires_on)}` : "No expiry"],
                status: r.status,
                flag: r.expiring ? { label: "Expiring soon", tone: "warning" } : null,
              }))}
            />
          }
          detail={open ? (
            <article>
              <DetailHeader title={labelFor(open.custom_label || open.category)} subtitle={`${open.reference} · ${open.responsible}`} status={open.status} menu={<ActionMenu actions={menu(open)} />} />
              <p className="prose">{open.scope}</p>
              <Facts items={[["Related to", open.related], ["Expires", open.expires_on ? formatDate(open.expires_on) : "No expiry"], ["Review", open.review_on ? formatDate(open.review_on) : null], ["May delegate", open.may_delegate ? "Yes" : "No"]]} />
              {open.incidents.length ? (
                <DetailSection title="Incidents">
                  <ul className="plain-list">{open.incidents.map((x, i) => <li key={i}><span>{x.description}</span><span className="muted small">{x.by}</span></li>)}</ul>
                </DetailSection>
              ) : null}
              <DetailSection title="History" isEmpty={!open.history.length}>
                <ol className="timeline">
                  {open.history.map((h, i) => (
                    <li key={i} className="timeline-item">
                      <span className="timeline-body">
                        <span className="timeline-title">{labelFor(h.action)}</span>
                        <span className="timeline-meta">{formatDateTime(h.at)} · {h.by}{h.note ? ` · ${h.note}` : ""}</span>
                      </span>
                    </li>
                  ))}
                </ol>
              </DetailSection>
            </article>
          ) : null}
        />
      )}
    </section>
  );
}

function Restricted({ ov, run }: { ov: Overview; run: Run }) {
  const [rows, setRows] = useState<Sens[] | null>(null);
  const [open, setOpen] = useState<SensDetail | null>(null);
  const load = useCallback(() => call<Sens[]>("/sensitive/").then(setRows).catch(() => setRows([])), []);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);
  const view = async (id: string) => setOpen(await call<SensDetail>(`/sensitive/${id}/`));
  const step = (s: string, note = "", fromDialog = false) =>
    open ? run(async () => { await act("sensitive-move", { id: open.id, step: s, note }); await view(open.id); await load(); }, "Updated.", fromDialog) : Promise.resolve();

  function record() {
    void askForm({
      title: "Record a restricted matter",
      intro: "Only you and the people you name can see it. Family administrators can't.",
      submitLabel: "Record privately",
      fields: [
        { name: "subject", label: "Subject", type: "text", required: true },
        { name: "category", label: "Kind of matter", type: "select", required: true, defaultValue: "business_dispute", options: opts(ov.sensitive_categories) },
        { name: "classification", label: "Kind of information", type: "select", required: true, defaultValue: "firsthand", options: opts(ov.classifications) },
        { name: "description", label: "What happened", type: "textarea", required: true },
        { name: "purpose", label: "Why it's being recorded", type: "text", required: true },
        { name: "source", label: "Source", type: "text" },
      ],
      onSubmit: (v) =>
        run(async () => {
          await act("sensitive", {
            subject: text(v, "subject"), category: text(v, "category"), classification: text(v, "classification"),
            description: text(v, "description"), purpose: text(v, "purpose"), source: text(v, "source"),
          });
          await load();
        }, "Recorded privately.", true),
    });
  }

  function grant() {
    if (!open) return;
    const record = open;
    void askForm({
      title: "Give access",
      submitLabel: "Give access",
      fields: [
        { name: "username", label: "Person", type: "person", valueKey: "username", required: true },
        { name: "can_review", label: "They may review it", type: "checkbox" },
      ],
      onSubmit: (v) => run(async () => { await act("sensitive-grant", { id: record.id, username: text(v, "username"), can_review: v.can_review === true }); await view(record.id); }, "Access given.", true),
    });
  }

  const noted = (title: string, label: string, s: string) =>
    void askForm({ title, submitLabel: title, fields: [{ name: "note", label, type: "textarea", required: true }], onSubmit: (v) => step(s, text(v, "note"), true) });

  return (
    <section aria-label="Restricted records">
      <div className="section-head">
        <p className="muted small"><Lock size={12} aria-hidden="true" /> Only you and the people you name can see these. Family administrators can&apos;t.</p>
        <NewButton onClick={record}>Record a restricted matter</NewButton>
      </div>
      {!rows ? <LoadState label="Loading" /> : (
        <ListDetail
          crumbLevel={2}
          open={Boolean(open)}
          onBack={() => setOpen(null)}
          crumb={open?.subject}
          placeholder="Choose a record."
          list={
            <RecordList
              label="Restricted records"
              selectedId={open?.id}
              onOpen={(id) => void view(id)}
              empty="None."
              items={rows.map((r) => ({ id: r.id, title: r.subject, facts: [labelFor(r.category), labelFor(r.classification), r.mine ? null : "Shared with you"], status: r.status }))}
            />
          }
          detail={open ? (
            <article aria-label="Restricted record">
              <DetailHeader
                title={open.subject}
                subtitle={`${labelFor(open.classification)} · ${open.note}`}
                status={open.status}
                primary={open.actions.includes("edit") && open.status === "draft" ? <Button type="button" onClick={() => void step("submit")}>Submit</Button> : null}
                menu={
                  <ActionMenu
                    actions={[
                      { label: "Start review", hidden: !open.actions.includes("review"), onSelect: () => void step("start_review") },
                      { label: "Confirm", hidden: !open.actions.includes("review"), onSelect: () => noted("Confirm", "Basis for confirming", "confirm") },
                      { label: "Resolve", hidden: !open.actions.includes("review"), onSelect: () => noted("Resolve", "Resolution", "resolve") },
                      { label: "Give access", hidden: !open.actions.includes("grant"), onSelect: grant },
                      { label: "Dispute", destructive: true, onSelect: () => noted("Dispute", "What is disputed?", "dispute") },
                    ]}
                  />
                }
              />
              <p className="prose">{open.description}</p>
              {open.access ? (
                <DetailSection title="Who has access" isEmpty={!open.access.length} empty="Only you.">
                  <ul className="plain-list">
                    {open.access.map((a) => (
                      <li key={a.id}>
                        <span>{a.username}{a.can_review ? <span className="muted small"> · reviewer</span> : null}</span>
                        <Button type="button" size="small" variant="quiet" onClick={() => void run(async () => { await act("sensitive-revoke", { id: open.id, access_id: a.id }); await view(open.id); }, "Access removed.")}>Remove</Button>
                      </li>
                    ))}
                  </ul>
                </DetailSection>
              ) : null}
              {open.access_log ? (
                <DetailSection title="Access log" isEmpty={!open.access_log.length}>
                  <ol className="timeline">
                    {open.access_log.map((x, n) => (
                      <li key={n} className="timeline-item">
                        <span className="timeline-body">
                          <span className="timeline-title">{labelFor(x.action)}</span>
                          <span className="timeline-meta">{formatDateTime(x.at)} · {x.by}</span>
                        </span>
                      </li>
                    ))}
                  </ol>
                </DetailSection>
              ) : null}
            </article>
          ) : null}
        />
      )}
    </section>
  );
}

function Released({ data }: { data: Record<string, unknown> | undefined }) {
  if (!data) return null;
  return (
    <dl className="released">
      {Object.entries(data).map(([k, v]) => (
        <div key={k}>
          <dt>{labelFor(k)}</dt>
          <dd>{v === null || v === undefined || v === "" ? <span className="muted">None</span> : typeof v === "object" ? <pre className="code">{JSON.stringify(v, null, 2)}</pre> : String(v)}</dd>
        </div>
      ))}
    </dl>
  );
}

function HandoverTab({ run }: { run: Run }) {
  const [d, setD] = useState<{ designated: Handover[]; undesignated: { id: string; name: string }[]; received: Handover[];
    awaiting_release?: { id: string; owner: string; owner_deceased: boolean; condition: string; recipient: string }[] } | null>(null);
  const load = useCallback(() => call<typeof d>("/handover/").then(setD).catch(() => setD(null)), []);
  useEffect(() => { void Promise.resolve().then(load); }, [load]);
  if (!d) return <LoadState label="Loading handover" />;
  return (
    <section aria-label="Handover" className="stack">
      <p className="muted small">Only relationships you designate are ever handed on, and only the parts you choose.</p>
      <section className="section-card">
        <div className="section-head"><h2>Designated</h2></div>
        {d.designated.length ? (
          <ul className="plain-list">
            {d.designated.map((h) => (
              <li key={h.id}>
                <span>{h.with} to <strong>{h.recipient}</strong><span className="muted small block">On {h.condition}: {h.parts.map(labelFor).join(", ")}</span></span>
                <span className="cluster">
                  <Status tone={statusTone(h.status)}>{labelFor(h.status)}</Status>
                  {h.status === "designated" ? <Button type="button" size="small" variant="quiet" onClick={() => void run(async () => { await act("handover-cancel", { id: h.id }); await load(); }, "Cancelled.")}>Cancel</Button> : null}
                </span>
              </li>
            ))}
          </ul>
        ) : <p className="empty-line">None.</p>}
        {d.undesignated.length ? <p className="muted small">Not designated: {d.undesignated.map((u) => u.name).join(", ")}</p> : null}
      </section>
      <section className="section-card">
        <div className="section-head"><h2>Handed over to you</h2></div>
        {d.received.length ? d.received.map((h) => (
          <article key={h.id} aria-label={`Received ${h.with}`} className="received">
            <h3>{h.with}</h3>
            <Released data={h.released} />
          </article>
        )) : <p className="empty-line">Nothing.</p>}
      </section>
      {d.awaiting_release ? (
        <section className="section-card">
          <div className="section-head"><h2>Awaiting release</h2></div>
          {d.awaiting_release.length ? (
            <ul className="plain-list">
              {d.awaiting_release.map((h) => (
                <li key={h.id}>
                  <span>{h.owner} to {h.recipient}<span className="muted small block">On {h.condition}{h.owner_deceased ? " · death recorded" : ""}</span></span>
                  <Button type="button" size="small" variant="secondary" onClick={() => withNote(run, "Release", "Evidence that the condition is met (for example, death certificate seen)", "Release", (evidence) => act("handover-release", { id: h.id, evidence }).then(load), "Released.")}>Release</Button>
                </li>
              ))}
            </ul>
          ) : <p className="empty-line">None.</p>}
        </section>
      ) : null}
    </section>
  );
}

function MapTab({ ov }: { ov: Overview }) {
  const [kind, setKind] = useState("individual");
  const [net, setNet] = useState<Net | null>(null);
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [path, setPath] = useState<string | null>(null);
  useEffect(() => { void Promise.resolve().then(() => call<Net>(`/map/?kind=${kind}&former=true`)).then(setNet).catch(() => setNet(null)); }, [kind]);
  const name = (id: string) => net?.nodes.find((n) => n.id === id)?.name || "Unknown";
  return (
    <section aria-label="Relationship map">
      <div className="filters">
        <SearchSelect aria-label="Which network" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="individual">My network</option>
          <option value="family">Family network</option>
          {ov.businesses.length ? <option value="organisation">Business networks</option> : null}
          <option value="all">Everything I can see</option>
        </SearchSelect>
        {net ? <span className="muted small">{net.note}</span> : null}
      </div>
      {!net ? <LoadState label="Loading the map" /> : (
        <>
          {net.links.length ? (
            <div className="ui-table-wrap">
              <table className="ui-table">
                <thead><tr><th scope="col">From</th><th scope="col">Connection</th><th scope="col">To</th><th scope="col">Status</th><th scope="col">Verification</th></tr></thead>
                <tbody>
                  {net.links.map((l) => (
                    <tr key={l.id}>
                      <td>{name(l.from)}</td>
                      <td>{labelFor(l.category)}</td>
                      <td>{name(l.to)}</td>
                      <td>{labelFor(l.status)}{l.historical ? " (historical)" : ""}</td>
                      <td>{labelFor(l.verification)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p className="empty-line">No connections to show.</p>}
          {net.mutual.length ? (
            <section className="section-card tree-tools">
              <div className="section-head"><h2>Shared connections</h2></div>
              <ul className="plain-list">{net.mutual.map((m) => <li key={m.node}><span>{m.node}</span><span className="muted small">{m.connected_through.join(", ")}</span></li>)}</ul>
            </section>
          ) : null}
          <section className="section-card tree-tools">
            <div className="section-head"><h2>How are two connected?</h2></div>
            <div className="cluster">
              <SearchSelect aria-label="From" value={a} onChange={(e) => setA(e.target.value)}><option value="">From</option>{net.nodes.map((n) => <option key={n.id} value={n.id}>{n.name}</option>)}</SearchSelect>
              <SearchSelect aria-label="To" value={b} onChange={(e) => setB(e.target.value)}><option value="">To</option>{net.nodes.map((n) => <option key={n.id} value={n.id}>{n.name}</option>)}</SearchSelect>
              <Button type="button" variant="secondary" disabled={!a || !b} onClick={() => void call<{ path: { from: string; to: string; via: string }[] | null }>(`/map/?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`)
                .then((r) => setPath(r.path ? r.path.map((s) => `${s.from} to ${s.to} (${s.via})`).join(", then ") : "No connection you can see."))}>Find</Button>
            </div>
            {path ? <p className="answer" aria-label="Connection path">{path}</p> : null}
          </section>
        </>
      )}
    </section>
  );
}
