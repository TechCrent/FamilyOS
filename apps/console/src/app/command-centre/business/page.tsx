"use client";

/**
 * D06 Business. Every business is its own workspace: the family sees the
 * registry basics; everything else depends on your role in that business.
 * Parties, contracts and projects stay in that workspace. A contract record
 * is not a signed instrument, and nothing on this page is posted to Finance.
 */
import { PeopleField, usePeopleFilter } from "@/components/ui/PeopleFilter";
import { RecordDocuments } from "@/components/RecordDocuments";
import { AreaMoney } from "../finance/areaMoney";
import { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { askConfirm, askForm } from "@/components/ui/ask";
import { ActionMenu } from "@/components/ui/ActionMenu";
import { Button } from "@/components/ui/Button";
import { DetailHeader } from "@/components/ui/Detail";
import { text, type FieldSpec, type FormValues } from "@/components/ui/FormDialog";
import { ListDetail } from "@/components/ui/ListDetail";
import { LoadState } from "@/components/ui/LoadState";
import { NewButton } from "@/components/ui/NewButton";
import { Notice } from "@/components/ui/Notice";
import { PageHeader } from "@/components/ui/PageHeader";
import { PersonPicker } from "@/components/ui/PersonPicker";
import { RecordList } from "@/components/ui/RecordList";
import { Status } from "@/components/ui/Status";
import { labelFor, formatDate, formatDateTime, statusTone } from "@/lib/format";
import { COUNTRIES, HOME_COUNTRY } from "@/lib/choices";
import { SectionNav } from "@/components/ui/SectionNav";
import { getFamilyGroupId, getToken, getUsername } from "@/lib/session";
import { SearchSelect } from "@/components/ui/SearchSelect";
import { useRecordOpened } from "@/lib/navigation";
import { Part, Split } from "@/components/ui/Split";
import { addEach, usePersonNames } from "@/lib/addMany";
import { useCrumb } from "@/components/ui/Crumbs";
import { CRUMB_LEVEL, INNER_PARAMS } from "@/lib/crumbs";

type Row = {
  id: string; public_id: string; name: string; structure: string; structure_label: string; industry: string; status: string;
  registered_by?: string | null;
  status_label: string; review_status: string; my_access: string[];
  can_review?: boolean; can_resubmit?: boolean; review_decisions?: string[];
};
type Interest = { id: string; kind_label: string; holder: string; share_percentage: string | null; voting_percentage: string | null;
  verification_status: string; verified_by: string | null; verification_basis: string; recorded_by: string | null; ended_on: string | null };
type Change = { id: string; from: string | null; to: string; percentage: string; effective_on: string; reason: string; status: string;
  proposed_by: string | null; decided_by: string | null; decision_note: string };
type Detail = Row & {
  note: string; description?: string; registration_number?: string; review_note?: string; proposed_by?: string; modules?: string[];
  units?: { id: string; kind: string; name: string }[];
  relationships?: { id: string; entity: string; kind_label: string; registration_number: string; ends_on: string | null }[];
  members?: { id: string; username: string; role: string; role_label: string; modules: string[]; expires_on: string | null; profession: string }[];
  interests?: Interest[]; changes?: Change[];
  appointments?: { id: string; role_label: string; who: string; starts_on: string; ends_on: string | null; basis: string; authority: string }[];
  licences?: { id: string; kind: string; name: string; authority: string; expires_on: string | null; state: string; renewed: boolean }[];
  events?: { at: string; by: string | null; action: string; to: string; note: string }[];
  commercial_notes?: boolean;
  commercial_note?: string;
  parties?: Party[];
  contracts?: Contract[];
  projects?: Project[];
};
type Party = {
  id: string; name: string; kind: string; kind_label: string; contact_id: string | null; status: string; private_notes?: string;
};
type Contract = {
  id: string; title: string; party_id: string | null; party_name: string | null; kind: string; kind_label: string; status: string;
  starts_on: string | null; ends_on: string | null; value_reference: string; document_id: string | null; owner: string | null;
  posted_to_finance: boolean;
};
type Milestone = { id: string; name: string; due_on: string | null; status: string };
type Project = {
  id: string; name: string; status: string; lead: string | null; starts_on: string | null; ends_on: string | null; members: string[];
  task_id: string | null; completion_note: string; cancel_reason: string; milestones: Milestone[];
  history: { at: string; by: string | null; action: string; note: string }[];
};
type Act = (fn: () => Promise<unknown>, done?: string) => void;

const label = (s: string) => labelFor(s);
const ROLES = ["administrator", "finance_admin", "hr_admin", "operations_manager", "compliance_officer", "auditor", "reviewer", "staff", "professional", "owner"];
const STATUSES = ["under_registration", "active", "suspended", "dormant", "restructuring", "under_acquisition", "under_liquidation", "dissolved", "sold", "historical", "archived"];
const MODULES = ["registry", "ownership", "governance", "compliance", "documents", "finance", "people", "contracts", "projects"];
function ctx() {
  return { token: getToken(), familyGroupId: getFamilyGroupId() };
}
function call<T>(path: string, method = "GET", body?: unknown) {
  return apiFetch<T>(`/businesses${path}`, { method, ...ctx(), body: body === undefined ? undefined : JSON.stringify(body) });
}
const msg = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong");

export default function BusinessPage() {
  const [rows, setRows] = useState<Row[]>([]);
  const [open, setOpen] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const recordId = params.get("id");
  useRecordOpened("Business", recordId);

  function selectBusiness(id: string | null) {
    const query = new URLSearchParams(params.toString());
    if (id) query.set("id", id);
    else query.delete("id");
    query.delete("tab");
    INNER_PARAMS.forEach((p) => query.delete(p));
    const next = query.toString();
    const url = next ? `${pathname}?${next}` : pathname;
    // Opening a business is one step Back undoes; closing it is not.
    if (id) router.push(url, { scroll: false });
    else router.replace(url, { scroll: false });
  }
  // The administrator view's filters. Workspaces are private to
  // each business, so "People" here means who registered it.
  const [people, setPeople] = usePeopleFilter();
  const [industry, setIndustry] = useState("");
  const [bstatus, setBstatus] = useState("");
  const [review, setReview] = useState("");
  const filterQuery = (() => {
    const q = new URLSearchParams();
    if (people.length) q.set("person", people.join(","));
    if (industry.trim()) q.set("industry", industry.trim());
    if (bstatus) q.set("status", bstatus);
    if (review) q.set("review", review);
    return q.toString() ? `?${q}` : "";
  })();

  const load = useCallback(async () => {
    try {
      setRows(await call<Row[]>(`/${filterQuery}`));
    } catch (e) {
      setError(msg(e));
    }
  }, [filterQuery]);
  useEffect(() => {
    if (getToken()) void Promise.resolve().then(load);
  }, [load]);
  useEffect(() => {
    if (!recordId || !getToken()) return;
    void call<Detail>(`/${recordId}/`).then(setOpen).catch((e) => setError(msg(e)));
  }, [recordId]);
  async function act(fn: () => Promise<unknown>, done?: string) {
    setError(null);
    setInfo(null);
    try {
      const out = await fn();
      if (out && typeof out === "object" && "public_id" in (out as Detail)) setOpen(out as Detail);
      if (done) setInfo(done);
      await load();
    } catch (e) {
      setError(msg(e));
    }
  }

  function register() {
    let duplicate = false;
    let values: FormValues | null = null;
    const body = (v: FormValues, confirm: boolean) => ({
      name: text(v, "name"), structure: text(v, "structure"), industry: text(v, "industry"),
      registration_number: text(v, "registration_number"), country: text(v, "country"), confirm_duplicate: confirm,
      run_by_person_id: text(v, "run_by_person_id"),
    });
    const done = async (d: Detail) => {
      selectBusiness(d.id);
      setOpen(d);
      setInfo("Submitted for review. The person you chose runs its workspace.");
      await load();
    };
    void askForm({
      title: "Register a business",
      intro: "The registration is reviewed. The family member you choose runs its workspace.",
      submitLabel: "Submit for review",
      fields: [
        { name: "name", label: "Business name", type: "text", required: true },
        { name: "run_by_person_id", label: "Who runs it", type: "person", valueKey: "person_id", required: true, help: "A family member runs the business. The console never does." },
        { name: "structure", label: "Legal structure", type: "select", required: true, defaultValue: "llc", options: STRUCTURES.map((v) => ({ value: v, label: labelFor(v) })) },
        { name: "industry", label: "Industry", type: "text" },
        { name: "registration_number", label: "Registration number", type: "text" },
        { name: "country", label: "Country", type: "select", defaultValue: HOME_COUNTRY, options: COUNTRIES },
      ],
      onSubmit: async (v) => {
        values = v;
        try {
          await done(await call<Detail>("/", "POST", body(v, false)));
        } catch (err) {
          if ((err as { code?: string }).code === "possible_duplicate") {
            duplicate = true;
            setError(msg(err));
            return;
          }
          throw err;
        }
      },
    }).then(async () => {
      if (!duplicate || !values) return;
      if (await askConfirm("A similar business is already registered. Register this one anyway?", { title: "Possible duplicate", confirmLabel: "Register anyway" })) {
        try {
          setError(null);
          await done(await call<Detail>("/", "POST", body(values, true)));
        } catch (e) {
          setError(msg(e));
        }
      }
    });
  }

  const shown = recordId && open?.id === recordId ? open : null;

  return (
    <div>
      <PageHeader
        title="Business"
        intro="The family's businesses. Each one runs its own workspace."
        note="You see the family registry of every business. What happens inside a business's workspace (its people, ownership, contracts and projects) is private to the business: its owners add people, or grant you read-only access."
        action={<NewButton onClick={register}>Register a business</NewButton>}
      />
      {error ? <Notice tone="error" onDismiss={() => setError(null)}>{error}</Notice> : null}
      {info ? <Notice onDismiss={() => setInfo(null)}>{info}</Notice> : null}
      <div className="filters" role="group" aria-label="Filter businesses">
        <div className="filters-people">
          <PeopleField label="Registered by" value={people} onChange={setPeople} />
        </div>
        <input aria-label="Industry" placeholder="Industry" value={industry} onChange={(e) => setIndustry(e.target.value)} />
        <SearchSelect aria-label="Status" value={bstatus} onChange={(e) => setBstatus(e.target.value)}>
          <option value="">Any status</option>
          {STATUSES.map((x) => <option key={x} value={x}>{label(x)}</option>)}
        </SearchSelect>
        <SearchSelect aria-label="Registration" value={review} onChange={(e) => setReview(e.target.value)}>
          <option value="">Any registration</option>
          <option value="pending">Pending review</option>
          <option value="needs_information">Needs information</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
        </SearchSelect>
        <span className="filters-count muted">{rows.length} {rows.length === 1 ? "business" : "businesses"}</span>
      </div>
      <ListDetail
        open={Boolean(recordId)}
        onBack={() => { selectBusiness(null); setOpen(null); }}
        crumb={shown?.name}
        placeholder="Choose a business to open its workspace."
        list={
          <RecordList
            label="Family business registry"
            selectedId={recordId}
            onOpen={(id) => selectBusiness(id)}
            empty="No businesses registered."
            items={rows.map((r) => ({
              id: r.id,
              title: r.name,
              facts: [r.structure_label, r.industry || null, r.registered_by ? `Registered by ${r.registered_by}` : null,
                r.my_access.includes("manage") ? "You manage it" : null],
              status: r.status,
              statusLabel: r.status_label,
              flag: r.review_status !== "approved" ? { label: labelFor(r.review_status), tone: "warning" } : null,
            }))}
          />
        }
        detail={shown ? <BusinessView b={shown} act={act} /> : recordId ? <LoadState label="Loading the business" /> : null}
      />
    </div>
  );
}

const STRUCTURES = ["sole_proprietorship", "partnership", "llc", "private_company", "public_company", "joint_venture", "cooperative", "trust", "informal", "unincorporated", "other"];

function BusinessView({ b, act }: { b: Detail; act: (fn: () => Promise<unknown>, done?: string) => void }) {
  const personName = usePersonNames("username");
  // The open tab lives in the address, so a reload keeps it.
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const section = params.get("tab") || "people";
  const setSection = (id: string) => {
    const query = new URLSearchParams(params.toString());
    query.set("tab", id);
    INNER_PARAMS.forEach((p) => query.delete(p));
    router.replace(`${pathname}?${query.toString()}`, { scroll: false });
  };
  const me = getUsername();
  const has = (t: string) => b.my_access.includes(t);
  const post = (action: string, body: object = {}) => call<Detail>(`/${b.id}/actions/${action}/`, "POST", body);
  // What a reviewer may decide now; while it waits for its sender, only reject. Older servers send no list.
  const decides = (d: string) => (b.can_review ?? has("review")) && (b.review_decisions ? b.review_decisions.includes(d) : true);
  function noted(title: string, labelText: string, submit: string, fn: (note: string) => Promise<unknown>, destructive = false) {
    void askForm({
      title, submitLabel: submit, destructive,
      fields: [{ name: "note", label: labelText, type: "textarea", required: true }],
      onSubmit: async (v) => { await fn(text(v, "note")); act(async () => undefined); },
    });
  }
  function dlg(title: string, submitLabel: string, fields: FieldSpec[], send: (v: FormValues) => Promise<unknown>, done?: string, destructive = false) {
    void askForm({
      title, submitLabel, destructive, fields,
      onSubmit: async (v) => {
        const out = await send(v);
        act(async () => out, done);
      },
    });
  }
  const listed = (id: string, hasData: boolean) => hasData || !b.modules || b.modules.includes(id);
  const sections = [
    ...(listed("people", !!b.members) ? [{ id: "people", label: "People" }] : []),
    ...(listed("ownership", !!b.interests) ? [{ id: "ownership", label: "Ownership" }] : []),
    ...(listed("governance", !!b.appointments) ? [{ id: "governance", label: "Governance" }] : []),
    ...(listed("compliance", !!b.licences) ? [{ id: "compliance", label: "Compliance" }] : []),
    ...(listed("contracts", !!b.parties || !!b.contracts) ? [{ id: "contracts", label: "Contracts" }] : []),
    ...(listed("projects", !!b.projects) ? [{ id: "projects", label: "Projects" }] : []),
    ...(has("manage") || has("read:finance") ? [{ id: "money", label: "Money" }] : []),
    ...(has("read:documents") ? [{ id: "documents", label: "Documents" }] : []),
    ...(has("manage") ? [{ id: "settings", label: "Settings" }] : []),
    ...(b.events?.length ? [{ id: "history", label: "History" }] : []),
  ];
  const current = sections.some((item) => item.id === section) ? section : sections[0]?.id;
  // The tab joins the trail when it is not the one a business opens on, or when something is open inside it.
  const opensOn = sections.some((item) => item.id === "people") ? "people" : sections[0]?.id;
  const insideTab = INNER_PARAMS.some((p) => params.get(p));
  const tabLabel = sections.find((item) => item.id === current)?.label;
  const clearTab = () => {
    const query = new URLSearchParams(params.toString());
    query.delete("tab");
    INNER_PARAMS.forEach((p) => query.delete(p));
    const next = query.toString();
    router.replace(next ? `${pathname}?${next}` : pathname, { scroll: false });
  };
  useCrumb(CRUMB_LEVEL.tab, tabLabel, clearTab, current !== opensOn || insideTab);
  return (
    <article aria-label={`Business detail ${b.name}`} className="property">
      <DetailHeader
        title={b.name}
        subtitle={[b.structure_label, b.industry, b.registration_number ? `Reg. ${b.registration_number}` : null, b.public_id].filter(Boolean).join(" · ")}
        status={b.status}
        statusLabel={b.status_label}
        primary={decides("approve") ? <Button type="button" onClick={() => act(() => post("review", { decision: "approve" }), "Registration approved.")}>Approve registration</Button> : b.can_resubmit ? <Button type="button" onClick={() => noted("Send it back for review", "What did you add or change?", "Send", (note) => post("resubmit", { note }))}>Send it back for review</Button> : null}
        menu={
          <ActionMenu
            actions={[
              { label: "Ask for more information", hidden: !decides("needs_information"), onSelect: () => noted("Ask for more information", "What more is needed?", "Send request", (note) => post("review", { decision: "needs_information", note })) },
              { label: "Reject registration", hidden: !decides("reject"), destructive: true, onSelect: () => noted("Reject registration", "Why reject it?", "Reject", (note) => post("review", { decision: "reject", note }), true) },
            ]}
          />
        }
      />
      <p className="muted small">
        {b.note} Registration: {labelFor(b.review_status)}{b.review_note ? ` (${b.review_note})` : ""}{b.proposed_by ? `, registered by ${b.proposed_by}` : ""}.
      </p>
      <SectionNav label="Workspace sections" kind="line" sections={sections} value={current || ""} onChange={setSection} />
      <div className="property-module">
      {current === "money" ? <AreaMoney kind="business" id={b.id} /> : null}
      {current === "people" && b.members ? (
        <section aria-label="Workspace">
          <h3>Workspace people</h3>
          <div className="section-head">
            <p className="muted small">Only these people can open this workspace&apos;s records.</p>
            {has("manage") ? <Button type="button" variant="secondary" size="small" onClick={() => dlg("Add someone to the workspace", "Add person", [
              { name: "usernames", label: "People", type: "people", valueKey: "username", required: true, taken: (b.members || []).map((m) => m.username), help: "An outside professional is added on their own." },
              { name: "role", label: "Role", type: "select", required: true, defaultValue: "staff", options: ROLES.map((r) => ({ value: r, label: label(r) })) },
              { name: "profession", label: "Profession", type: "text", help: "Only for an outside professional." },
              { name: "purpose", label: "Purpose of access", type: "text", help: "Only for an outside professional." },
              { name: "expires_on", label: "Access expires", type: "date", help: "Only for an outside professional." },
              ...MODULES.map((m): FieldSpec => ({ name: `m_${m}`, label: `Professional may open ${m}`, type: "checkbox" })),
            ], (v) => {
              const names = Array.isArray(v.usernames) ? v.usernames : [];
              if (text(v, "role") === "professional" && names.length > 1) throw new Error("Add outside professionals one at a time, each with their own expiry.");
              return addEach("usernames", names, personName, (username) => post("member", {
                username, role: text(v, "role"), profession: text(v, "profession"), purpose: text(v, "purpose"), expires_on: text(v, "expires_on"),
                modules: MODULES.filter((m) => v[`m_${m}`] === true),
              }));
            }, "Added to the workspace.")}>Add people</Button> : null}
          </div>
          <ul className="plain-list">
            {b.members.map((m) => (
              <li key={m.id}>
                <span>
                  <strong>{m.username}</strong> <span className="muted small">{m.role_label}</span>
                  <span className="muted small block">{[m.modules.length ? m.modules.join(", ") : null, m.profession || null, m.expires_on ? `Until ${m.expires_on}` : null].filter(Boolean).join(" · ")}</span>
                </span>
                {has("manage") ? <Button type="button" size="small" variant="quiet" onClick={() => dlg(`Remove ${m.username}`, "Remove", [{ name: "reason", label: "Why end their access?", type: "textarea", required: true }],
                  (v) => post("end-member", { id: m.id, reason: text(v, "reason") }), undefined, true)}>Remove</Button> : null}
              </li>
            ))}
          </ul>
          {b.units?.length ? <p className="muted small">Branches and units: {b.units.map((u) => `${u.name} (${u.kind})`).join(", ")}</p> : null}
          {b.relationships?.length ? <p className="muted small">Legal entities: {b.relationships.map((r) => `${r.entity}, ${r.kind_label}${r.ends_on ? " (ended)" : ""}`).join("; ")}</p> : null}
          {has("edit:registry") ? (
            <div className="cluster">
              <Button type="button" size="small" variant="quiet" onClick={() => dlg("Add a branch", "Add branch", [{ name: "name", label: "Branch name", type: "text", required: true }],
                (v) => post("unit", { kind: "branch", name: text(v, "name") }))}>Add a branch</Button>
              <Button type="button" size="small" variant="quiet" onClick={() => dlg("Add a legal entity", "Add legal entity", [
                { name: "name", label: "Legal entity name", type: "text", required: true },
                { name: "registration_number", label: "Registration number", type: "text" },
              ], (v) => post("legal-entity", { name: text(v, "name"), registration_number: text(v, "registration_number") }))}>Add a legal entity</Button>
            </div>
          ) : null}
        </section>
      ) : null}

      {current === "ownership" && b.interests ? (
        <section aria-label="Ownership">
          <h3>Ownership</h3>
          <div className="section-head">
            <p className="muted small">A claim counts once a verifier checks it.</p>
            {has("basic") ? <Button type="button" variant="secondary" size="small" onClick={() => dlg("Report an ownership claim", "Report claim", [
              { name: "holder_name", label: "Holder", type: "text", required: true },
              { name: "share_percentage", label: "Economic share (%)", type: "number", min: 0, max: 100, step: 0.01 },
              { name: "voting_percentage", label: "Voting share (%)", type: "number", min: 0, max: 100, step: 0.01 },
            ], async (v) => {
              await call(`/${b.id}/interests/`, "POST", { holder_name: text(v, "holder_name"), share_percentage: text(v, "share_percentage"), voting_percentage: text(v, "voting_percentage"), kind: "shareholder" });
              return call<Detail>(`/${b.id}/`);
            }, "Claim recorded; a verifier checks it.")}>Report a claim</Button> : null}
          </div>
          {b.interests.length ? (
            <ul className="plain-list" aria-label="Interests">
              {b.interests.map((i) => (
                <li key={i.id}>
                  <span>
                    <strong>{i.holder}</strong> <span className="muted small">{i.kind_label}</span>
                    <span className="muted small block">
                      {[i.share_percentage ? `${i.share_percentage}% economic` : null, i.voting_percentage ? `${i.voting_percentage}% voting` : null,
                        i.verified_by ? `${i.verified_by}: ${i.verification_basis}` : i.recorded_by ? `Reported by ${i.recorded_by}` : null, i.ended_on ? "Ended" : null].filter(Boolean).join(" · ")}
                    </span>
                  </span>
                  <span className="cluster">
                    <Status tone={statusTone(i.verification_status)}>{label(i.verification_status)}</Status>
                    <ActionMenu
                      label={`Actions for ${i.holder}`}
                      actions={[
                        { label: "Verify", hidden: !(["reported", "under_review"].includes(i.verification_status) && has("verify")) || i.recorded_by === me,
                          onSelect: () => dlg("Verify this interest", "Verify", [{ name: "basis", label: "Evidence and basis", type: "textarea", required: true }], (v) => post("verify-interest", { id: i.id, decision: "verified", basis: text(v, "basis") }), "Verified.") },
                        { label: "Propose a transfer", hidden: !(i.verification_status === "verified" && !i.ended_on && has("edit:ownership")),
                          onSelect: () => dlg("Propose a transfer", "Propose", [
                            { name: "to_holder_name", label: "Who receives the share?", type: "text", required: true },
                            { name: "percentage", label: "Percentage that moves", type: "number", required: true, min: 0, max: 100, step: 0.01 },
                            { name: "reason", label: "The transaction", type: "text", required: true, help: "Sale, gift, inheritance and so on." },
                          ], (v) => post("propose-change", { from_interest_id: i.id, to_holder_name: text(v, "to_holder_name"), percentage: text(v, "percentage"), reason: text(v, "reason"), effective_on: new Date().toISOString().slice(0, 10) }),
                          "Change proposed; it applies once a verifier approves it.") },
                        { label: "Dispute", destructive: true, hidden: !(["reported", "under_review"].includes(i.verification_status) && has("verify")) || i.recorded_by === me,
                          onSelect: () => dlg("Dispute this interest", "Dispute", [{ name: "basis", label: "Why disputed?", type: "textarea", required: true }], (v) => post("verify-interest", { id: i.id, decision: "disputed", basis: text(v, "basis") }), undefined, true) },
                      ]}
                    />
                  </span>
                </li>
              ))}
            </ul>
          ) : <p className="empty-line">{has("verify") && !has("read:ownership") ? "Nothing waiting for you." : "No ownership recorded."}</p>}
          {(b.changes || []).length ? (
            <>
              <h4 className="sub-head">Proposed changes</h4>
              <ul className="plain-list" aria-label="Ownership changes">
                {(b.changes || []).map((c) => (
                  <li key={c.id}>
                    <span>{c.percentage}% from {c.from} to {c.to} <span className="muted small">{c.reason}</span>
                      {c.decided_by ? <span className="muted small block">{c.decided_by}: {c.decision_note}</span> : null}</span>
                    <span className="cluster">
                      <Status tone={statusTone(c.status)}>{label(c.status)}</Status>
                      {c.status === "proposed" && has("verify") ? (
                        <ActionMenu label="Decide this change" actions={[
                          { label: "Approve change", onSelect: () => dlg("Approve the change", "Approve", [{ name: "note", label: "Basis for approving", type: "textarea", required: true }], (v) => post("decide-change", { id: c.id, approve: true, note: text(v, "note") }), "Change approved and applied.") },
                          { label: "Reject change", destructive: true, onSelect: () => dlg("Reject the change", "Reject", [{ name: "note", label: "Why reject?", type: "textarea", required: true }], (v) => post("decide-change", { id: c.id, approve: false, note: text(v, "note") }), undefined, true) },
                        ]} />
                      ) : null}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          ) : null}
        </section>
      ) : null}

      {current === "governance" && b.appointments ? (
        <section aria-label="Governance">
          <h3>Directors, officers and signatories</h3>
          <div className="section-head">
            <p className="muted small">Legal appointments. They don&apos;t give anyone access to this workspace.</p>
            {has("edit:governance") ? <Button type="button" variant="secondary" size="small" onClick={() => dlg("Record an appointment", "Record appointment", [
              { name: "role", label: "Appointment", type: "select", required: true, defaultValue: "director", options: ["director", "secretary", "officer", "signatory", "board_member", "committee_member", "senior_manager", "partner"].map((r) => ({ value: r, label: label(r) })) },
              { name: "name", label: "Name", type: "text", required: true },
              { name: "basis", label: "Basis", type: "text", required: true, help: "Resolution, filing and so on." },
              { name: "starts_on", label: "Starts", type: "date", required: true, defaultValue: new Date().toISOString().slice(0, 10) },
              { name: "authority", label: "Authority", type: "text" },
            ], (v) => post("appoint", { role: text(v, "role"), name: text(v, "name"), basis: text(v, "basis"), starts_on: text(v, "starts_on"), authority: text(v, "authority") }), "Appointment recorded.")}>Record an appointment</Button> : null}
          </div>
          {b.appointments.length ? (
            <ul className="plain-list">
              {b.appointments.map((a) => (
                <li key={a.id}>
                  <span><strong>{a.who}</strong> <span className="muted small">{a.role_label}</span>
                    <span className="muted small block">Since {a.starts_on}{a.ends_on ? ` until ${a.ends_on}` : ""} · {a.basis}{a.authority ? ` · ${a.authority}` : ""}</span></span>
                  {!a.ends_on && has("edit:governance") ? <Button type="button" size="small" variant="quiet" onClick={() => dlg("End the appointment", "End", [{ name: "reason", label: "Why did it end?", type: "textarea", required: true }],
                    (v) => post("end-appointment", { id: a.id, reason: text(v, "reason") }))}>End</Button> : null}
                </li>
              ))}
            </ul>
          ) : <p className="empty-line">No appointments recorded.</p>}
        </section>
      ) : null}

      {current === "compliance" && b.licences ? (
        <section aria-label="Compliance">
          <h3>Licences, permits and filings</h3>
          <div className="section-head">
            <span />
            {has("edit:compliance") ? <Button type="button" variant="secondary" size="small" onClick={() => dlg("Add a licence or filing", "Add", [
              { name: "kind", label: "Kind", type: "select", required: true, defaultValue: "licence", options: ["licence", "permit", "tax_registration", "filing", "registration", "other"].map((k) => ({ value: k, label: label(k) })) },
              { name: "name", label: "Name", type: "text", required: true },
              { name: "authority", label: "Issuing authority", type: "text" },
              { name: "expires_on", label: "Expires", type: "date" },
            ], (v) => post("licence", { kind: text(v, "kind"), name: text(v, "name"), authority: text(v, "authority"), expires_on: text(v, "expires_on") }))}>Add a licence or filing</Button> : null}
          </div>
          {b.licences.length ? (
            <ul className="plain-list">
              {b.licences.map((l) => (
                <li key={l.id}>
                  <span><strong>{l.name}</strong> <span className="muted small">{label(l.kind)}</span>
                    <span className="muted small block">{[l.authority, l.expires_on ? `Expires ${l.expires_on}` : null, l.renewed ? "Renewed" : null].filter(Boolean).join(" · ")}</span></span>
                  {l.state !== "ok" ? <Status tone="danger">{label(l.state)}</Status> : <Status tone="success">In date</Status>}
                </li>
              ))}
            </ul>
          ) : <p className="empty-line">None recorded.</p>}
        </section>
      ) : null}

      {current === "contracts" ? (
        <Split label="Contracts" kind="pill">
          {b.contracts ? <Part label="Contracts"><ContractsSection key={`${b.id}-contracts`} b={b} act={act} /></Part> : null}
          {b.parties ? <Part label="Customers and suppliers"><PartiesSection key={`${b.id}-parties`} b={b} act={act} /></Part> : null}
        </Split>
      ) : null}
      {current === "projects" && b.projects ? <ProjectsSection key={`${b.id}-projects`} b={b} act={act} /> : null}
      {/* Registration, licences, contracts, accounts. */}
      {current === "documents" ? <RecordDocuments recordType="Business" recordId={b.id} /> : null}

      {current === "settings" && has("manage") && b.review_status !== "approved" ? (
        <p className="empty-line">Modules and status open once the registration is approved. A family verifier or family administrator approves it, on the phone or here; not the person who registered it.</p>
      ) : null}
      {current === "settings" && has("manage") && b.review_status === "approved" ? (
        <section aria-label="Settings">
          <h3>Modules</h3>
          <p className="muted small">Turning a module off keeps its records readable but stops new work in it.</p>
          <ul className="toggle-list">
            {MODULES.map((m) => (
              <li key={m}>
                <label className="check">
                  <input type="checkbox" checked={(b.modules || []).includes(m)} disabled={m === "registry"}
                    onChange={(e) => act(() => post("modules", { modules: e.target.checked ? [...(b.modules || []), m] : (b.modules || []).filter((x) => x !== m) }), `${labelFor(m)} turned ${e.target.checked ? "on" : "off"}.`)} />
                  {label(m)}
                </label>
              </li>
            ))}
          </ul>
          <h4 className="sub-head">Status</h4>
          <Button type="button" variant="secondary" size="small" onClick={() => dlg("Change the business status", "Change status", [
            { name: "status", label: "New status", type: "select", required: true, options: STATUSES.map((st) => ({ value: st, label: label(st) })) },
            { name: "note", label: "Reason", type: "textarea", help: "Required when dissolving, selling, archiving, suspending or liquidating." },
          ], (v) => {
            const status = text(v, "status");
            if (["dissolved", "sold", "historical", "archived", "suspended", "under_liquidation"].includes(status) && !text(v, "note")) throw new Error("Give a reason for this status.");
            return post("status", { status, note: text(v, "note") });
          }, "Status changed.")}>Change status</Button>
        </section>
      ) : null}

      {current === "history" && b.events?.length ? (
        <section aria-label="History">
          <ul className="list">{b.events.map((e, n) => <li key={n} className="muted">{formatDateTime(e.at)} · {e.by || "system"} · {label(e.action)}{e.to ? ` → ${label(e.to)}` : ""}{e.note ? ` · ${e.note}` : ""}</li>)}</ul>
        </section>
      ) : null}
      </div>
    </article>
  );
}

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

function PartiesSection({ b, act }: { b: Detail; act: Act }) {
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

function ContractsSection({ b, act }: { b: Detail; act: Act }) {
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

function ProjectsSection({ b, act }: { b: Detail; act: Act }) {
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
